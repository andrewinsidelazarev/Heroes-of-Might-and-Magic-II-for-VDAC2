#!/usr/bin/env python3
"""HMM2BATL.PAK — потоковый PAK экрана БОЯ (battle). Категория стрим-архитектуры
(spg-загрузчик + PAK по категориям: карты/города/бои/музыка/SFX). Стримится с SD в
Battle_Enter (НЕ SPG), как HMM2TOWN/MENU.PAK.

Поле боя по оригиналу fheroes2 (battle_interface.cpp / battle_cell.cpp / monster_info.cpp):
- фон по грунту CBKG* (640×443; здесь Grass = CBKGGRMT) базовым слоем @ (0,0);
- гекс-сетка board 11×9: cell 44×52, origin area+(89,62), шаг ряда 42, нечёт.ряд −22;
- боевой спрайт монстра = monsterIcnIds[id] (Peasant=PEASANT.ICN, Archer=ARCHER.ICN, …),
  кадр СТОЙКИ = [1] (кадр 0 — пустышка 1×1); защитник зеркалится (смотрит влево);
- армия атакующего в левой колонке (cells 11/22/33), защитника — в правой (21/32/43).

Композлю 640×480 (поле 443 + панель 37), режу на 2 битмапа (640×256 + 640×224) — оба ×1.6 ≤511.
Эмитит Source/ASM/generated_battle.inc: BATTLE_PAL_RAMG, Battle_DL (×1.6), метаданные PAK.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from agg_tools import read_agg_index_with_expansion
from object_atlas import agg_entry, decode_icn_sprite, read_icn, read_palette
from pak_builder import build_pak, TYPE_RAMG_BLOB, SECTOR
from viewport_pack import align, decode_icn_indices, palette_argb4444_opaque

ROOT = Path(__file__).resolve().parents[2]
AGG_PATH = ROOT / "Assets" / "Original" / "DATA" / "HEROES2.AGG"
BATTLE_INC = ROOT / "Source" / "ASM" / "generated_battle.inc"
BATTLE_PAK_PATH = ROOT / "Build" / "HMM2BATL.PAK"

BATTLE_RAMG_BASE = 0x000000         # сцена эксклюзивна (menu|adventure|town|battle) → общий base 0
BATTLE_W, BATTLE_H = 640, 480
# Разрез 640×480 на два битмапа (>511 при ×1.6). y=240: 240×1.6=384 ЦЕЛОЕ → 384+384=768
# ровно, без округления → НЕТ шва (на y=256: 256×1.6=409.6 дробное → 0.6px щель = чёрная линия).
BATTLE_SPLIT = 240
TRANSPARENT = 0
BACKDROP = 0

BG_NAME = "CBKGGRMT.ICN"            # Grass+Mountains (грунт по умолчанию)

# Гекс-сетка (battle_cell.cpp:258-259; battle_cell.h widthPx=44 heightPx=52, cellHeightVerSide=32).
WIDTH_IN_CELLS = 11
CELL_W, CELL_H = 44, 52
CELL_OX, CELL_OY = 89, 62
ROW_STEP = CELL_H - (CELL_H - 32) // 2   # 52 - 10 = 42

def cell_pos(idx):
    row, col = idx // WIDTH_IN_CELLS, idx % WIDTH_IN_CELLS
    x = CELL_OX - (CELL_W // 2 if row % 2 else 0) + CELL_W * col
    y = CELL_OY + ROW_STEP * row
    return x, y                       # верх-лево ячейки (44×52)


# Гекс-тень наведённой клетки — РЕПЛИКА fheroes2 DrawHexagonShadow (battle_interface.cpp:478):
# полупрозрачная ТЁМНАЯ шестиугольная тень (не яркий прямоугольник!). Маска: index1=тень, 0=прозр.
# Объединение симметрично сужающихся (по 2px с боков) и растущих (по 2px ввысь) прямоугольников
# вокруг центра ячейки → шестиугольник. horizSpace=1 (как курсорная тень _hexagonCursorShadow).
SHADOW_ALPHA = 4                       # ЗОНА ХОДА = fheroes2 DrawHexagonShadow(4) = СВЕТЛАЯ тень
                                       # (image.cpp:841 тени-таблицы 2..5, 2=тёмная/5=светлая; 4=светлая).
                                       # Было 9 (≈60% черноты) — выдуманные тёмные блоки, НЕ по оригиналу.
HOVER_SHADOW_ALPHA = 2                 # _hexagonCursorShadow = DrawHexagonShadow(2, 1)
GRID_COLOR_INDEX = 226                 # GetColorId(0x68,0x8C,0x04) in the exact KB.PAL

def make_hex_shadow_mask(horiz_space=1):
    l = 13
    w, h = CELL_W, CELL_H
    mask = bytearray(w * h)            # 0=прозрачно, 1=тень
    rx, ry, rw, rh = horiz_space, l - 1, w + 1 - horiz_space * 2, 2 * l + 4
    i = 0
    while i < w // 2:
        for x in range(rw):
            for y in range(rh):
                px, py = rx + x, ry + y
                if 0 <= px < w and 0 <= py < h:
                    mask[py * w + px] = 1
        ry -= 1
        rh += 2
        rx += 1 if i == 0 else 2
        rw -= 2 if i == 0 else 4
        i += 2
    return bytes(mask)


def make_hex_direction_lut() -> bytes:
    """Exact Cell::GetTriangleDirection for every integer pixel of one hex.

    OpenHMM2 performs the test in coordinates multiplied by ``infl == 12`` and
    assigns shared triangle edges to the first matching direction.  Keeping
    that order in a small GlobalData LUT makes both hit ownership and the sword
    cursor literal without spending overlay bytes on eight cross products.
    Rows cover local y=5..47 and columns local x=0..44; #FF is outside.
    """
    infl = 12
    center = (22 * infl, 26 * infl)
    p1 = (0 * infl, 10 * infl)
    p2 = (22 * infl, 0 * infl)
    p3 = (44 * infl, 10 * infl)
    p4 = (44 * infl, 42 * infl)
    p5 = (22 * infl, 52 * infl)
    p6 = (0 * infl, 42 * infl)
    half12 = ((p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2)
    half23 = ((p2[0] + p3[0]) // 2, (p2[1] + p3[1]) // 2)
    half45 = ((p4[0] + p5[0]) // 2, (p4[1] + p5[1]) // 2)
    half56 = ((p5[0] + p6[0]) // 2, (p5[1] + p6[1]) // 2)
    triangles = (
        (center, p1, half12),       # TOP_LEFT
        (center, half12, half23),   # TOP
        (center, half23, p3),       # TOP_RIGHT
        (center, p3, p4),           # RIGHT
        (center, p4, half45),       # BOTTOM_RIGHT
        (center, half45, half56),   # BOTTOM
        (center, half56, p6),       # BOTTOM_LEFT
        (center, p1, p6),           # LEFT
    )

    def in_abc(base, pt1, pt2, pt3):
        a = ((pt1[0] - base[0]) * (pt2[1] - pt1[1])
             - (pt2[0] - pt1[0]) * (pt1[1] - base[1]))
        b = ((pt2[0] - base[0]) * (pt3[1] - pt2[1])
             - (pt3[0] - pt2[0]) * (pt2[1] - base[1]))
        c = ((pt3[0] - base[0]) * (pt1[1] - pt3[1])
             - (pt1[0] - pt3[0]) * (pt3[1] - base[1]))
        return ((a >= 0 and b >= 0 and c >= 0)
                or (a < 0 and b < 0 and c < 0))

    out = bytearray()
    for y in range(5, 48):
        for x in range(45):
            point = (x * infl, y * infl)
            if point == center:
                out.append(8)       # AttackDirection::CENTER
                continue
            out.append(next((direction for direction, tri in enumerate(triangles)
                             if in_abc(point, *tri)), 0xFF))
    assert len(out) == 45 * 43
    return bytes(out)

# Боевые юниты — ДИНАМИЧЕСКИЕ: спрайты в RAM_G (отдельно от фона), Render_Battle рисует по
# таблице состояния. ★АНИМАЦИЯ ПО ОРИГИНАЛУ (BIN <MON>_FRM.BIN, парсинг = fheroes2 bin_info.cpp):
# кадры ТРИМЛЕНЫ по факт. bbox (полные faithful-наборы 280К < прежних прорежённых паддед 415К),
# per-кадр запись (addrN, addrR, w, h, size, ox/oy в 1/16 суперпикселей) + таблицы
# последовательностей per (тип, группа). Позиция кадра = anchor клетки (центр-X, низ+cellYOffset)
# + кадровые ox/oy (GetTroopPosition, battle_interface.cpp:502; reflect: x=cx−w−ox+1).
# ТАЙМИНГИ (дефолт BattleSpeed=4 → как в BIN): общий тик 120мс=6 кадров@48.83Гц;
# движение moveSpeed/8 (465/8≈58мс=3к); стрельба shootSpeed/len (850/7≈121мс=6к);
# idle: STATIC + раз в idleDelay×(75..125%) один вариант по priorities.
UNIT_TYPES = [("PEASANT.ICN", 1), ("ARCHER.ICN", 1), ("SPRITE.ICN", 1), ("DWARF.ICN", 1)]
UNIT_BIN = ["PEAS_FRM.BIN", "ARCHRFRM.BIN", "SPRITFRM.BIN", "DWARFFRM.BIN"]
# Ростер-индекс (type) → engine monster id (enum Monster). Peasant/Archer = игрок (Knight),
# Sprite/Dwarf = враг (Sorceress, дефолт-армия класса: Army::Reset tier1 Sprite + tier2 Dwarf).
# ★НЕ type+1: Sprite id=21, Dwarf id=22 (type+1 совпадал бы лишь для первых монстров) →
# battle.asm читает статы через BattleTypeToMonId[type], НЕ INC A.
UNIT_MONID = [1, 2, 21, 22]                            # MONS32/статы #91 индекс = id-1
BIN_ANIM_NAMES = ["MOVE_START", "MOVE_TILE_START", "MOVE_MAIN", "MOVE_TILE_END", "MOVE_STOP",
                  "MOVE_ONE", "TEMPORARY", "STATIC", "IDLE1", "IDLE2", "IDLE3", "IDLE4", "IDLE5",
                  "DEATH", "WINCE_UP", "WINCE_END", "ATTACK1", "ATTACK1_END", "DOUBLEHEX1",
                  "DOUBLEHEX1_END", "ATTACK2", "ATTACK2_END", "DOUBLEHEX2", "DOUBLEHEX2_END",
                  "ATTACK3", "ATTACK3_END", "DOUBLEHEX3", "DOUBLEHEX3_END",
                  "SHOOT1", "SHOOT1_END", "SHOOT2", "SHOOT2_END", "SHOOT3", "SHOOT3_END"]
FRAME_MS = 1000.0 / 48.828            # кадр TS-Config ≈ 20.48мс
BATTLE_FRAME_DELAY_MS = 120           # game_delays.cpp:114 (idle/атака/смерть/wince кадр)
CELL_Y_OFFSET = -9                    # battle_interface.cpp:91

# DialogBattleSummary (battle_dialogs.cpp + ICN::getAnimatedIcnIndex). Frame 0
# is the base restored at every sequence boundary; visible frames are inclusive.
# Keep this literal: the reference test and generated metadata audit it directly.
RESULT_ANIMATION_SEQUENCES = {
    1: (("WINCMBT.ICN", 1, 20, True),),
    2: (
        ("CMBTLOS1.ICN", 1, 30, False),
        ("CMBTLOS2.ICN", 1, 29, False),
        ("CMBTLOS3.ICN", 1, 22, True),
    ),
}
RESULT_ANIMATION_DELAY_MS = 75        # Game::DelayType::BATTLE_DIALOG_DELAY
RESULT_BANNER_W = 223                 # WINLOSE animation ROI 231x133 minus its 4px border
RESULT_BANNER_H = 125
RESULT_BANNER_BYTES = RESULT_BANNER_W * RESULT_BANNER_H
RESULT_BANNER_STRIDE = ((RESULT_BANNER_BYTES + SECTOR - 1) // SECTOR) * SECTOR

# Battle::Interface::FadeArena -> FadeDisplayWithPalette(..., 5, 300, 5).
# Palette id 5 is the fourth real transform in engine/image.cpp (the first two
# transform-table rows are sentinels). Keep this exact literal: normal builds
# must not depend on the neighbouring OpenHMM2 checkout.
BATTLE_RESULT_FADE_PALETTE = 5
BATTLE_RESULT_FADE_STEPS = 5
BATTLE_RESULT_FADE_DURATION_MS = 300
BATTLE_RESULT_FADE_STEP_MS = BATTLE_RESULT_FADE_DURATION_MS // BATTLE_RESULT_FADE_STEPS
BATTLE_RESULT_FADE_STEP_TICKS = 3     # 3 / 48.828 Hz = 61.44 ms, nearest hardware cadence
BATTLE_RESULT_FADE_STAGE_STRIDE = 512 + 32
RESULT_FADE_TRANSFORM_5 = (
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 11, 12, 13, 14, 15, 16,
    17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32,
    33, 34, 35, 36, 36, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48,
    49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 62, 64,
    65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80,
    81, 82, 83, 84, 84, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96,
    97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 107, 109, 110, 111, 112,
    113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128,
    129, 130, 130, 132, 133, 134, 135, 136, 137, 138, 139, 140, 141, 142, 143, 144,
    145, 146, 147, 148, 149, 150, 151, 151, 153, 154, 155, 156, 157, 158, 159, 160,
    161, 162, 163, 164, 165, 166, 167, 168, 169, 170, 171, 172, 173, 174, 174, 176,
    177, 178, 179, 180, 181, 182, 183, 184, 185, 186, 187, 188, 189, 190, 191, 192,
    193, 194, 195, 196, 197, 197, 199, 200, 201, 202, 203, 204, 205, 206, 207, 208,
    209, 210, 211, 212, 213, 213, 214, 215, 216, 217, 218, 219, 220, 221, 223, 224,
    225, 226, 227, 228, 229, 230, 230, 75, 75, 75, 75, 75, 75, 75, 75, 75, 75,
    75, 243, 244, 245, 245, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
)
assert len(RESULT_FADE_TRANSFORM_5) == 256


def parse_frm_bin(data, monster_id=None):
    """BIN → dict групп (bin_info.cpp:236: count@243+idx, кадры@277+idx*16) + тайминги/приоритеты."""
    import struct as _s
    seqs = {}
    for idx, name in enumerate(BIN_ANIM_NAMES):
        cnt = data[243 + idx]
        if 0 < cnt <= 16:
            seqs[name] = [data[277 + idx * 16 + f] for f in range(cnt)]
    # DWARFFRM.BIN shipped with a broken KILL sequence. OpenHMM2 deliberately
    # replaces it in bin_info.cpp with the seven actual death frames.
    if monster_id == 22:
        seqs["DEATH"] = list(range(49, 56))
    idle_n = min(data[117], 5)
    projectile_offsets = [
        (_s.unpack_from("<h", data, 174 + i * 4)[0],
         _s.unpack_from("<h", data, 176 + i * 4)[0])
        for i in range(3)
    ]
    # OpenHMM2 aligns Archer/Ranger path starts with the arrow in the last
    # shooting frame (bin_info.cpp:136-145). These corrected values, not the
    # raw DOS BIN coordinates, are the reference behavior.
    if monster_id in (2, 3):
        corrections = ((-30, 5), (-46, -5), (-30, -40))
        projectile_offsets = [
            (x + corrections[i][0], y + corrections[i][1])
            for i, (x, y) in enumerate(projectile_offsets)
        ]
    projectile_count = min(data[186], 12)
    return {
        "seqs": seqs,
        "idle_n": idle_n,
        "idle_priorities": [_s.unpack_from("<f", data, 118 + i * 4)[0] for i in range(idle_n)],
        "idle_delay_ms": _s.unpack_from("<I", data, 158)[0],
        "move_ms": _s.unpack_from("<I", data, 162)[0],
        "shoot_ms": _s.unpack_from("<I", data, 166)[0],
        "flight_ms": _s.unpack_from("<I", data, 170)[0],
        # Positional metadata consumed verbatim by
        # Battle::Interface::RedrawTroopCount (bin_info.cpp:232-233).
        "troop_count_offset_left": _s.unpack_from("<i", data, 235)[0],
        "troop_count_offset_right": _s.unpack_from("<i", data, 239)[0],
        "projectile_offsets": projectile_offsets,
        "projectile_angles": [_s.unpack_from("<f", data, 187 + i * 4)[0]
                              for i in range(projectile_count)],
    }


# Complete OpenHMM2 group catalog used by the current four-creature fixture.
# Centre-direction and background frames stay resident; top/bottom action-only
# frames share the 167 KiB modal/result scratch area and are streamed on demand.
ANIM_GROUPS = ["STATIC", "IDLE1", "IDLE2", "IDLE3", "MOVE_MAIN",
               "ATTACK1", "ATTACK1_END", "ATTACK2", "ATTACK2_END",
               "ATTACK3", "ATTACK3_END", "SHOOT1", "SHOOT1_END",
               "SHOOT2", "SHOOT2_END", "SHOOT3", "SHOOT3_END",
               "DEATH", "WINCE_UP", "WINCE_END", "FLY_UP", "FLY_LAND"]
RESIDENT_ANIM_GROUPS = {"STATIC", "IDLE1", "IDLE2", "IDLE3", "MOVE_MAIN",
                        "ATTACK2", "ATTACK2_END", "SHOOT2", "SHOOT2_END",
                        "DEATH", "WINCE_UP", "WINCE_END", "FLY_UP", "FLY_LAND"}
# Two largest Sprite centre-attack frames move into the already existing action
# cache. Their 11,912 bytes make room for the complete literal CMSECO battle
# cursor set while leaving STATIC/idle/corpse pixels persistent under result.
ACTION_CACHE_EXTRA_FRAMES = {2: {28, 29}}
BATTLE_CURSOR_FRAMES = (0, 1, 3, 5, 6, 7, 8, 9, 0xA, 0xB, 0xC, 2)
UNIT_GROUPS = [ANIM_GROUPS for _ in UNIT_TYPES]
# Состояние юнитов: (тип, cell, side, count). Раскладка fheroes2 battle_army.cpp:85 GROUPED:
# атак. Peasant×40@22/Archer×4@33 (игрок, вправо side0). Защ. = дефолт-армия Sorceress:
# Sprite×15@32 (tier1) + Dwarf×8@43 (tier2), зеркало side1 (Army::Reset defaultArmy).
UNIT_STATE = [(0, 22, 0, 40), (1, 33, 0, 4), (2, 32, 1, 15), (3, 43, 1, 8)]

STAND_FRAME = 1                       # кадр стойки (STATIC); [0] пустышка 1×1


def _blit(canvas, idx, w, h, dx, dy, reflect=False, cw=BATTLE_W, ch=BATTLE_H):
    for y in range(h):
        yy = dy + y
        if not (0 <= yy < ch):
            continue
        for x in range(w):
            v = idx[y * w + (w - 1 - x) if reflect else y * w + x]
            if v == TRANSPARENT:
                continue
            xx = dx + x
            if 0 <= xx < cw:
                canvas[yy * cw + xx] = v


def load_battle(palette):
    agg, ent = read_agg_index_with_expansion(AGG_PATH)
    canvas = bytearray([BACKDROP]) * (BATTLE_W * BATTLE_H)

    def icn_frame(name, frame):
        h, e = read_icn(agg_entry(agg, ent, name))[frame]
        return decode_icn_indices(h, e), h["w"], h["h"], h.get("ox", 0), h.get("oy", 0)

    # 1) Фон поля CBKG* (640×443) @ (0,0).
    bg, bw, bh, _, _ = icn_frame(BG_NAME, 0)
    for y in range(min(bh, BATTLE_H)):
        for x in range(min(bw, BATTLE_W)):
            canvas[y * BATTLE_W + x] = bg[y * bw + x]

    # Default OpenHMM2 battlefield grid: CMBTMISC[0], shifted one pixel down,
    # visible monochrome pixels recoloured to KB.PAL[226]. It belongs to the
    # persistent ground layer and therefore costs no resident RAM_G at runtime.
    grid_src, gw, gh, _, _ = icn_frame("CMBTMISC.ICN", 0)
    assert (gw, gh) == (45, 52)
    grid = bytearray(gw * (gh + 1))
    for y in range(gh):
        for x in range(gw):
            if grid_src[y * gw + x] != TRANSPARENT:
                grid[(y + 1) * gw + x] = GRID_COLOR_INDEX
    for cell in range(WIDTH_IN_CELLS * 9):
        x, y = cell_pos(cell)
        _blit(canvas, grid, gw, gh + 1, x, y)

    # 1b) COVR (большой грунт-декор, battle_interface.cpp:2448) — ВРЕМЕННО УБРАН: запечённый в сплит-фон
    #     ×1.6 он бьётся на шве y=240 (сдвиг строк). Переделать отдельным ×1.6-спрайтом поверх, не в фон.

    # 2) Боевые юниты в композит НЕ вшиваются — они ДИНАМИЧЕСКИЕ (спрайты в RAM_G, рисуются
    #    Render_Battle по таблице состояния; см. extract_units/emit_inc). Так юниты можно двигать.

    # 3) Нижняя панель боя (battle_interface.cpp:1482-1499) — band y[443..480) 37px:
    #    Auto(TEXTBAR4 49×18)@(0,443) над Settings(TEXTBAR6 49×19)@(0,461) — низ-лево;
    #    статус-бар Status_upper(TEXTBAR8 543×20)@(49,443)+Status_lower(TEXTBAR9 543×17)@(49,463);
    #    Skip(TEXTBAR0 49×37)@(591,443) — низ-право. (TEXTBAR ox/oy=0.)
    panel = [(4, 0, 443), (6, 0, 461), (8, 49, 443), (9, 49, 463), (0, 591, 443)]
    for frame, dx, dy in panel:
        s, w, h, _ox, _oy = icn_frame("TEXTBAR.ICN", frame)
        _blit(canvas, s, w, h, dx, dy)
    return bytes(canvas)


def _crop_icn_frame(agg, ent, name, fr, put):
    """ICN-кадр с кропом (2,0,w−2,h−1) — как fheroes2 agg_image.cpp:1198 для малых кнопок
    (срезает запечённую тень). Возврат (addr, w, h) через put()."""
    h, e = read_icn(agg_entry(agg, ent, name))[fr]
    idx = decode_icn_indices(h, e)
    w, hh = h["w"], h["h"]
    cw, ch = w - 2, hh - 1
    out = bytearray(cw * ch)
    for y in range(ch):
        out[y * cw:(y + 1) * cw] = idx[y * w + 2:y * w + 2 + cw]
    return (put(bytes(out)), cw, ch)


def load_units(agg, ent):
    # ★ПО ОРИГИНАЛУ: тримленные кадры (свой bbox из ICN — ox/oy = якорные смещения fheroes2)
    # + зеркала + BIN-последовательности групп + тайминги. Возврат: список per ТИП:
    #   {order: [icnIdx...], slot: {icn→номер}, frames: {icn: (blobN, blobR, w, h, ox, oy)},
    #    seqs: {группа: [icnIdx...]}, info: тайминги BIN}
    out = []
    for ti, (name, _stand) in enumerate(UNIT_TYPES):
        icn = read_icn(agg_entry(agg, ent, name))
        info = parse_frm_bin(agg_entry(agg, ent, UNIT_BIN[ti]), UNIT_MONID[ti])
        if ti == 2:  # Sprite: Open flight = takeoff, cruise, landing + stand.
            info["seqs"]["FLY_UP"] = list(info["seqs"]["MOVE_START"])
            info["seqs"]["FLY_LAND"] = list(info["seqs"]["MOVE_STOP"]) + list(info["seqs"]["STATIC"])
        # Tables iterate the common group enum; groups absent in the original
        # monster BIN (for example SHOOT on non-archers) remain a STATIC fallback.
        seqs = {g: info["seqs"][g] for g in UNIT_GROUPS[ti] if g in info["seqs"]}
        order = sorted({f for s in seqs.values() for f in s})
        resident_order = sorted({f for g, s in seqs.items() if g in RESIDENT_ANIM_GROUPS for f in s})
        frames = {}
        for fr in order:
            h, e = icn[fr]
            blob = bytes(decode_icn_indices(h, e))
            w, hh = h["w"], h["h"]
            # Keep one pixel copy. FT812 mirrors side 1 with BITMAP_TRANSFORM_A/C;
            # pre-mirrored blobs waste roughly half of the 1 MiB RAM_G budget.
            frames[fr] = (blob, None, w, hh, h.get("ox", 0), h.get("oy", 0))
        out.append({"order": order, "resident": set(resident_order),
                    "slot": {f: i for i, f in enumerate(order)},
                    "frames": frames, "seqs": seqs, "info": info})
    return out


# Статус-сообщения нижней панели — строки OpenHMM2/fheroes2
# (battle_interface.cpp:2889/2914/2928/3009). Полевые Move/Fly/Attack/View
# собираются в ASM из коротких фрагментов + 4-типного BattleEvtMoveNameTab:
# целая строка может быть шире 255px, а фрагментная запись FT812 хранит ширину в 1 байте.
# Shoot так же составляется с живым _shotsLeft. Только три длинные
# подсказки кнопок остаются готовыми DL-спрайтами; BattleStatusMsg 17..19.
STATUS_BUTTON_MESSAGES = ["Automatic combat modes", "Customize system options", "Skip this unit"]
STATUS_TURN_MAX = 10                 # предрендер "Turn 1".."Turn 10" (номер раунда, fheroes2 "Turn %{turn}")


TEXT_FONT = "FONT.ICN"               # нормальный шрифт fheroes2 (FontType::normalWhite), как статус-бар
TEXT_SCALE = 1.6                     # пред-масштаб глифов под ×1.6-UI, ГЛАДКО (антиалиас) — не FT812-NEAREST
TEXT_SPACE_W = {"FONT.ICN": 6, "SMALFONT.ICN": 4}

def render_text_mask(agg, ent, text, font=None, scale=None):
    """Строка → антиалиас-маска (idx 0..15 = уровень альфы белого) шрифтом FONT.ICN, пред-масштаб
    ×1.6 ГЛАДКО (PIL BILINEAR) → НЕ рвётся аппаратным NEAREST (см. fonts-native-no-1p6-upscale).
    На FT812 блитится НАТИВНО (transform 256). Возврат (mask, W, H) уже масштабированного размера."""
    from PIL import Image
    font = font or TEXT_FONT
    scale = scale or TEXT_SCALE
    space_w = TEXT_SPACE_W.get(font, 6)
    fn = read_icn(agg_entry(agg, ent, font))
    glyphs, total_w, max_h = [], 0, 0
    for c in text:
        if c == " ":
            glyphs.append((None, space_w, 0, 0)); total_w += space_w; continue
        h, e = fn[ord(c) - 32]
        gi = decode_icn_indices(h, e)
        gw, gh, goy = h["w"], h["h"], h.get("oy", 0)
        glyphs.append((gi, gw, gh, goy)); total_w += gw
        max_h = max(max_h, gh + goy)
    W0, H0 = max(1, total_w), max_h + 1
    base = Image.new("L", (W0, H0), 0)
    bp = base.load()
    x = 0
    for gi, gw, gh, goy in glyphs:
        if gi is not None:
            for yy in range(gh):
                py = goy + yy
                if 0 <= py < H0:
                    for xx in range(gw):
                        if gi[yy * gw + xx] != TRANSPARENT:
                            bp[x + xx, py] = 255
        x += gw
    W, H = max(1, round(W0 * scale)), max(1, round(H0 * scale))
    sc = base.resize((W, H), Image.BILINEAR).load()
    mask = bytearray(W * H)
    for yy in range(H):
        for xx in range(W):
            mask[yy * W + xx] = sc[xx, yy] >> 4          # 0..15 (4-бит индекс альфы)
    return bytes(mask), W, H


# Окно итога боя — ПО ИСХОДНИКУ fheroes2 StandardWindow::render (ui_window.cpp:139) +
# DialogBattleSummary (battle_dialogs.cpp:474). Константы StandardWindow (ui_window.cpp:35-44):
WIN_BORDER = 16            # borderSize = borderWidthPx
WIN_EDGE = 43             # borderEdgeOffset
WIN_TRANS = 10            # transitionSize (10px дизеринг-бленды — ОПУЩЕНЫ, аппаратно незначимо)
WIN_BGOFS = 22            # backgroundOffset (= cornerSize при hasBackground)
WIN_TEXTW = 303          # bsTextWidth; активная область = +32 ширина, 424 высота
WIN_TEXTY = 160          # bsTextYOffset


def _wblit(cv, CW, CH, src, sw, sx, sy, dx, dy, w, h, opaque=True):
    for y in range(h):
        yy = dy + y
        if not (0 <= yy < CH):
            continue
        for x in range(w):
            xx = dx + x
            if not (0 <= xx < CW):
                continue
            v = src[(sy + y) * sw + (sx + x)]
            if not opaque and v == TRANSPARENT:
                continue
            cv[yy * CW + xx] = v


def compose_win_dialog(agg, ent):
    """Окно итога боя строго по DialogBattleSummary: StandardWindow (углы/верт.края WINLOSE[0],
    гориз.края SURDRBKG[0], тайл-фон STONEBAK[0]) + регион анимации WINLOSE[0]{43,32,231,133}
    без запечённого результата + заголовок + блок потерь + кнопка OK. 223x125 banner поверх
    этого нейтрального композита выбирается и стримится рантаймом. Рамка — faithful
    render_standard_window; внешняя тень — глобальная Render_WindowShadowDL."""
    from standard_window import render_standard_window

    def spr(name, fr=0):
        h, e = read_icn(agg_entry(agg, ent, name))[fr]
        return decode_icn_indices(h, e), h["w"], h["h"], h.get("ox", 0), h.get("oy", 0)

    activeW, activeH = WIN_TEXTW + 32, 424
    # ★Рамка окна = faithful StandardWindow (dithering-переходы, углы/бордюры/фон точно по
    # ui_window.cpp render()). Возвращает paletted-буфер _windowArea; контент рисуем поверх @ (16,16).
    _fb, CW, CH, _bo = render_standard_window(agg, ent, activeW, activeH, True)
    cv = bytearray(_fb)
    # Рамка региона анимации. Внутри пока только нейтральный WINLOSE background;
    # самостоятельный 223x125 result banner рисуется отдельным DL поверх.
    V, VW, VH, _, _ = spr("WINLOSE.ICN")
    roiX, roiY = WIN_BORDER, WIN_BORDER
    animX, animY = roiX + (activeW-231)//2 + 4, roiY + 21
    _wblit(cv, CW, CH, V, VW, 43, 32, animX-4, animY-4, 231, 133)
    # кнопка OK (BUTTON_SMALL_OKAY_GOOD -> ориг. SYSTEM.ICN OKAY), BOTTOM_CENTER, поля {0,5}
    ok, okw, okh, _, _ = spr("SYSTEM.ICN", 1)
    okx, oky = roiX + (activeW-okw)//2, roiY + activeH-okh-5
    ok_bg = bytearray(okw * okh)
    for yy in range(okh):
        ok_bg[yy * okw:(yy + 1) * okw] = cv[(oky + yy) * CW + okx:(oky + yy) * CW + okx + okw]
    _wblit(cv, CW, CH, ok, okw, 0, 0, okx, oky, okw, okh, opaque=False)
    # Pressed SYSTEM[2] must be drawn over the pre-button window background,
    # not over released SYSTEM[1] (its transparent edge pixels otherwise leak).
    okp, okpw, okph, _, _ = spr("SYSTEM.ICN", 2)
    assert (okpw, okph) == (okw, okh)
    ok_pressed = bytearray(ok_bg)
    _wblit(ok_pressed, okw, okh, okp, okpw, 0, 0, 0, 0, okw, okh, opaque=False)
    # ТЕКСТ окна НЕ запекаем в ×1.6-битмап (рвёт глифы) — возвращаем список надписей, рисуются
    # отдельными НАТИВНЫМИ спрайтами поверх (см. Battle_RenderWinText). y = ЛОКАЛЬНЫЙ в диалоге.
    sy = roiY + WIN_TEXTY
    cofs = sy + 96
    #  Заголовок faithful по BattleResult (battle_dialogs.cpp:507-527): победа=yellow «A glorious victory!»,
    #  поражение=white «Your forces suffer a bitter defeat.». Тег видимости: 1=победа, 2=поражение, 0=всегда.
    #  Строки потерь (Attacker/Defender) — ДИНАМИЧНЫ (Battle_RenderCasualties); здесь только заголовки секции.
    texts = [("A glorious victory!", "yellow", sy, "FONT.ICN", 1),
             ("Your forces suffer a bitter defeat.", "white", sy, "FONT.ICN", 2),
             ("Battlefield Casualties", "white", cofs, "SMALFONT.ICN", 0),
             ("Attacker", "white", cofs + 15, "SMALFONT.ICN", 0),
             ("Defender", "white", cofs + 75, "SMALFONT.ICN", 0)]
    #  Локальные Y линий потерь (под «Attacker»/«Defender»); faithful +36/+96 (battle_dialogs.cpp:591/603).
    cas_atk_ly = cofs + 36
    cas_def_ly = cofs + 96
    return (bytes(cv), CW, CH, texts, cas_atk_ly, cas_def_ly,
            (bytes(ok_pressed), okx, oky, okw, okh), (animX, animY))


def compose_result_banner_frames(agg, ent):
    """Build the 101 independent 223x125 DialogBattleSummary animation frames.

    Every streamed frame is self-contained: WINLOSE's inner background, the
    current ICN sequence's frame 0, then one visible frame. This reproduces
    setupAnimation/updateAnimation without depending on the previous RAM_G
    buffer contents when the two ping-pong destinations alternate.
    """

    wh, we = read_icn(agg_entry(agg, ent, "WINLOSE.ICN"))[0]
    winlose = decode_icn_indices(wh, we)
    inner_x, inner_y = 43 + 4, 32 + 4
    assert inner_x + RESULT_BANNER_W <= wh["w"]
    assert inner_y + RESULT_BANNER_H <= wh["h"]
    inner = bytearray(RESULT_BANNER_BYTES)
    for y in range(RESULT_BANNER_H):
        src = (inner_y + y) * wh["w"] + inner_x
        dst = y * RESULT_BANNER_W
        inner[dst:dst + RESULT_BANNER_W] = winlose[src:src + RESULT_BANNER_W]

    flat_frames = []
    sequences = []
    result_starts = {}
    for result, definitions in RESULT_ANIMATION_SEQUENCES.items():
        result_starts[result] = len(sequences)
        for icn_name, first, last, loop in definitions:
            icn = read_icn(agg_entry(agg, ent, icn_name))
            assert first == 1 and len(icn) == last + 1, \
                f"{icn_name}: expected base 0 + visible [{first}..{last}], got {len(icn)} frames"
            base_h, base_e = icn[0]
            base = decode_icn_indices(base_h, base_e)
            flat_start = len(flat_frames)
            for frame_id in range(first, last + 1):
                canvas = bytearray(inner)
                _wblit(canvas, RESULT_BANNER_W, RESULT_BANNER_H,
                       base, base_h["w"], 0, 0, base_h.get("ox", 0), base_h.get("oy", 0),
                       base_h["w"], base_h["h"], opaque=False)
                frame_h, frame_e = icn[frame_id]
                frame = decode_icn_indices(frame_h, frame_e)
                _wblit(canvas, RESULT_BANNER_W, RESULT_BANNER_H,
                       frame, frame_h["w"], 0, 0, frame_h.get("ox", 0), frame_h.get("oy", 0),
                       frame_h["w"], frame_h["h"], opaque=False)
                assert len(canvas) == RESULT_BANNER_BYTES
                flat_frames.append(bytes(canvas))
            sequences.append({
                "result": result,
                "icn": icn_name,
                "first": first,
                "last": last,
                "loop": loop,
                "flat_start": flat_start,
                "count": last - first + 1,
            })

    assert len(flat_frames) == 101
    assert result_starts == {1: 0, 2: 1}
    return flat_frames, sequences, result_starts


# --- ПКМ-попап инфо отряда (Dialog::ArmyInfo, dialog_armyinfo.cpp:516, flags=ZERO) ---
# Жёлтый шрифт fheroes2 = CopyICNWithPalette(FONT, PAL::YELLOW_FONT) = индекс-ремап yellowTextTable
# (engine/pal.cpp:31): глиф-индексы 10..36 → жёлтые оттенки KB.PAL 114..130.
YELLOW_TEXT_TABLE = {
    10: 114, 11: 115, 12: 115, 13: 116, 14: 117, 15: 117, 16: 118, 17: 119, 18: 119,
    19: 120, 20: 121, 21: 121, 22: 122, 23: 123, 24: 123, 25: 124, 26: 125, 27: 125,
    28: 126, 29: 127, 30: 127, 31: 128, 32: 129, 33: 129, 34: 130, 35: 130, 36: 130,
}
AI_SPEED_STR = ["Standing", "Crawling", "Very Slow", "Slow", "Average", "Fast",
                "Very Fast", "Ultra Fast", "Blazing", "Instant"]     # Speed::String (speed.cpp:84)
AI_NAMES = ["Peasants", "Archers", "Sprites", "Dwarves"]   # Troop::GetName=GetPluralName(count);
                                     # ед.число при count==1 — отклонение (имя запечено; TODO RAM_G)
AI_STATS = {0: dict(atk=1, dfn=1, dmin=1, dmax=1, hp=1, spd=2, shots=0),      # из monster_info.cpp
            1: dict(atk=5, dfn=3, dmin=2, dmax=3, hp=10, spd=2, shots=12),
            2: dict(atk=4, dfn=2, dmin=1, dmax=2, hp=2, spd=4, shots=0),      # [21] Sprite
            3: dict(atk=6, dfn=5, dmin=2, dmax=4, hp=20, spd=2, shots=0)}     # [22] Dwarf


def compose_armyinfo(agg, ent, unit_type):
    """Попап ПКМ-инфо отряда: ГОТОВЫЙ спрайт VIEWARMY[0] + имя (normalYellow, ремап) + статы
    (DrawMonsterStats @ (x+400,y+37): лейбл право-выровнен к x+397, ':' на x+397, значение от
    x+406, шаг 16, normalWhite=глифы FONT.ICN как есть) + описания способностей (у Peasant/Archer
    пусты). ДИНАМИКУ (Count в боксе 80/223/125×23, Hit Points Left, Shots Left) и спрайт монстра
    (атлас юнитов боя, reflect по стороне) рисует РАНТАЙМ. Возврат (buf, W, H, hpl_y, shots_y)."""
    h, e = read_icn(agg_entry(agg, ent, "VIEWARMY.ICN"))[0]
    W, H = h["w"], h["h"]
    cv = bytearray(decode_icn_indices(h, e))
    st = AI_STATS[unit_type]
    fnt = read_icn(agg_entry(agg, ent, "FONT.ICN"))
    fsm = read_icn(agg_entry(agg, ent, "SMALFONT.ICN"))
    SPACE_W = {"FONT.ICN": 6, "SMALFONT.ICN": 4}

    def glyphs_w(f, fname, text):
        return sum(SPACE_W[fname] if c == " " else f[ord(c) - 32][0]["w"] for c in text)

    def draw(f, fname, text, x, y, remap=None):
        """Faithful-блит глифов ИНДЕКСАМИ (не одноцветно): белый = как есть, жёлтый = remap."""
        cx = x
        for c in text:
            if c == " ":
                cx += SPACE_W[fname]
                continue
            gh, ge = f[ord(c) - 32]
            gi = decode_icn_indices(gh, ge)
            gw, gy, goy = gh["w"], gh["h"], gh.get("oy", 0)
            for yy in range(gy):
                py = y + goy + yy
                if not (0 <= py < H):
                    continue
                for xx in range(gw):
                    v = gi[yy * gw + xx]
                    if v == TRANSPARENT:
                        continue
                    if remap is not None:
                        v = remap.get(v, v)
                    if 0 <= cx + xx < W:
                        cv[py * W + cx + xx] = v
            cx += gw
        return cx

    # имя: normalYellow @ (29 + (227−w)/2, 37+2)
    name = AI_NAMES[unit_type]
    nw = glyphs_w(fnt, "FONT.ICN", name)
    draw(fnt, "FONT.ICN", name, 29 + (227 - nw) // 2, 37 + 2, remap=YELLOW_TEXT_TABLE)
    # статы (DrawMonsterStats @ dst=(400,37)): колонки эталона
    dstX, dstY = 400, 37
    right_x = dstX - 3                    # ':' и правый край лейбла
    left_x = dstX + 6                     # значения
    y = dstY + 2
    hpl_y = shots_y = 0xFF

    def stat_row(label, value, yrow, dynamic=False):
        draw(fnt, "FONT.ICN", ":", right_x, yrow)
        lw = glyphs_w(fnt, "FONT.ICN", label)
        draw(fnt, "FONT.ICN", label, max(right_x - lw, dstX - 123), yrow)
        if not dynamic:
            draw(fnt, "FONT.ICN", value, left_x, yrow)

    stat_row("Attack Skill", str(st["atk"]), y);              y += 16
    stat_row("Defense Skill", str(st["dfn"]), y);             y += 16
    if st["shots"] > 0:
        stat_row("Shots Left", "", y, dynamic=True)           # значение — рантайм (трекинг шотов)
        shots_y = y;                                          y += 16
    dmg = str(st["dmin"]) if st["dmin"] == st["dmax"] else f"{st['dmin']}-{st['dmax']}"
    stat_row("Damage", dmg, y);                               y += 16
    stat_row("Hit Points", str(st["hp"]), y);                 y += 16
    stat_row("Hit Points Left", "", y, dynamic=True)          # в бою count>0 всегда; значение — рантайм
    hpl_y = y;                                                y += 16
    stat_row("Speed", AI_SPEED_STR[st["spd"]], y);            y += 16
    stat_row("Morale", "Normal", y);                          y += 16   # без героя мораль/удача Normal
    stat_row("Luck", "Normal", y)
    # описания способностей (getMonsterPropertiesDescription): у Peasant/Archer abilities пусты →
    # блок пуст (для будущих типов — smallWhite @ (37,185), 3 строки по 210px).
    return bytes(cv), W, H, hpl_y, shots_y


H2D_PATH = ROOT.parent / "OpenHMM2" / "files" / "data" / "resurrection.h2d"


def _read_h2d_image(name):
    """Мини-ридер fheroes2 resurrection.h2d (h2d_file.cpp): магия H2D\\x02 + count, записи
    (offset,size,LE32-длина имени,имя); файл = zlib; image = LE32 w,h,x,y + isSingleLayer +
    индексы KB.PAL [+ transform-слой: 0=пиксель, иначе прозрачный]."""
    import struct as _s
    import zlib as _z
    data = H2D_PATH.read_bytes()
    assert data[:4] == b"H2D\x02", "не resurrection.h2d v2"
    (count,) = _s.unpack_from("<I", data, 4)
    pos = 8
    for _ in range(count):
        off, size, nlen = _s.unpack_from("<III", data, pos)
        pos += 12
        nm = data[pos:pos + nlen].decode()
        pos += nlen
        if nm == name:
            raw = _z.decompress(data[off:off + size])
            w, h, _x, _y = _s.unpack_from("<iiii", raw, 0)
            single = raw[16] != 0
            pix = bytes(raw[17:17 + w * h])
            if not single:
                tr = raw[17 + w * h:17 + 2 * w * h]
                pix = bytes(p if t == 0 else TRANSPARENT for p, t in zip(pix, tr))
            return pix, w, h
    raise KeyError(name)


def compose_battle_settings(agg, ent):
    """Окно настроек боя (openBattleOptionDialog, battle_dialogs.cpp:260): StandardWindow
    289×272 + 5 опций (ui_option_item drawOption: иконка 65×65, титул smallWhite над иконкой
    (y−12, поле 87 c переносом и подъёмом строк), значение под (y+65+6)) + OKAY BOTTOM_CENTER
    {0,5}. Ряд1 (y=31): Speed CSPANEL[0] @x20, Interface SPANEL[16] @x112, Auto Spell Casting
    CSPANEL[6] @x204; ряд2 (y=141): Audio SPANEL[1] @x53, Hot Keys hotkeys_icon (h2d) @x171.
    ДИНАМИКА рантайм: иконка Speed (вбейкан кадр 0; кадры 1/2 поверх на bg-подложке), строка
    «Speed: N» (маски ×1.6), OKAY pressed. Отступления: тени иконок (addGradientShadow)
    опущены; Auto Spell Casting = Off статично (спеллов в порте нет); подменю Interface/
    Audio/Hot Keys не открываются (Audio/HotKeys — новоделы fheroes2, у нас нечего настраивать).
    Возврат (buf, CW, CH, meta)."""
    from standard_window import render_standard_window
    fb, CW, CH, _bo = render_standard_window(agg, ent, 289, 272, True)
    cv = bytearray(fb)
    fsm = read_icn(agg_entry(agg, ent, "SMALFONT.ICN"))
    SPACE = 4

    def s_tw(t):
        return sum(SPACE if c == " " else fsm[ord(c) - 32][0]["w"] for c in t)

    def draw_str(t, x, y):
        cx = x
        for c in t:
            if c == " ":
                cx += SPACE
                continue
            gh, ge = fsm[ord(c) - 32]
            gi = decode_icn_indices(gh, ge)
            gw, gg, goy = gh["w"], gh["h"], gh.get("oy", 0)
            for yy in range(gg):
                py = y + goy + yy
                if not (0 <= py < CH):
                    continue
                for xx in range(gw):
                    v = gi[yy * gw + xx]
                    if v != TRANSPARENT and 0 <= cx + xx < CW:
                        cv[py * CW + cx + xx] = v
            cx += gw

    def draw_field(t, cx_center, y_last, field=87):
        """Перенос по словам в поле field px, построчный центр; последняя строка на y_last
        (title.height()−title.height(maxWidth) подъёмом, lineH=11)."""
        words, lines, cur = t.split(" "), [], ""
        for wd in words:
            cand = wd if not cur else cur + " " + wd
            if not cur or s_tw(cand) <= field:
                cur = cand
            else:
                lines.append(cur)
                cur = wd
        lines.append(cur)
        y0 = y_last - (len(lines) - 1) * 11
        for i, ln in enumerate(lines):
            draw_str(ln, cx_center - s_tw(ln) // 2, y0 + i * 11)

    def spr(name, fr):
        h, e = read_icn(agg_entry(agg, ent, name))[fr]
        return decode_icn_indices(h, e), h["w"], h["h"]

    def blit(src, sw, sh, dx, dy):
        for yy in range(sh):
            for xx in range(sw):
                v = src[yy * sw + xx]
                if v != TRANSPARENT:
                    cv[(dy + yy) * CW + dx + xx] = v

    def grab(dx, dy, gw, gh):
        return bytes(cv[(dy + yy) * CW + dx + xx] for yy in range(gh) for xx in range(gw))

    OPTS = [(20, 31, "CSPANEL.ICN", 0, "Speed", None),           # value «Speed: N» — рантайм
            (112, 31, "SPANEL.ICN", 16, "Interface", "Settings"),
            (204, 31, "CSPANEL.ICN", 6, "Auto Spell Casting", "Off"),
            (53, 141, "SPANEL.ICN", 1, "Audio", "Settings"),
            (171, 141, None, 0, "Hot Keys", "Configure")]        # иконка из h2d
    speed_bg = None
    for ox, oy, icn, fr, title, value in OPTS:
        bx, by = 16 + ox, 16 + oy
        if icn is None:
            ic, iw, ih = _read_h2d_image("hotkeys_icon.image")
        else:
            ic, iw, ih = spr(icn, fr)
        if title == "Speed":
            speed_bg = grab(bx, by, 65, 65)     # подложка под рантайм-иконки CSPANEL[1]/[2]
        blit(ic, iw, ih, bx, by)
        cxc = bx + 32
        draw_field(title, cxc, by - 12)
        if value is not None:
            draw_field(value, cxc, by + 65 + 6)
    ok, okw, okh = spr("SYSTEM.ICN", 1)          # BUTTON_SMALL_OKAY_GOOD → ориг. SYSTEM OKAY
    okx, oky = 16 + (289 - okw) // 2, 16 + 272 - okh - 5
    okay_bg = grab(okx, oky, okw, okh)           # подложка под pressed-кадр
    blit(ok, okw, okh, okx, oky)
    meta = {"speed_icon": (36, 47), "speed_bg": speed_bg,
            "okay": (okx, oky, okw, okh), "okay_bg": okay_bg,
            "speed_val_c": 36 + 32, "speed_val_y": 47 + 65 + 6}
    return bytes(cv), CW, CH, meta


# --- ПКМ-справки боя (showStandardTextMessage, Dialog::ZERO — показ пока ПКМ зажат):
#     заголовок normalYellow + тело normalWhite в рамке BUYBUILD (dialog_box.cpp).
#     Тексты — ТОЧНО из battle_interface.cpp:3283/3298/3314 и battle_dialogs.cpp:336-356.
HELP_WINDOWS = [
    ("Automatic Combat Modes",
     "Choose between proceeding the combat in auto combat mode or in quick combat mode."),
    ("System Options", "Allows you to customize the combat screen."),
    ("Skip",
     "Skips the current creature. The current creature ends its turn and does not get to go again until the next round."),
    ("Speed", "Set the speed of combat actions and animations."),
    ("Interface Settings", "Change the interface settings of the game."),
    ("Auto Spell Casting",
     "Toggle whether or not the computer will cast spells for you when auto combat is on. (Note: This does not affect spell casting for computer players in any way, nor does it affect quick combat.)"),
    ("Audio", "Change the audio settings of the game."),
    ("Hot Keys", "Check and configure all the hot keys present in the game."),
    ("Okay", "Exit this menu."),
    ("Okay", "Click to leave the battle results."),
]
HELP_TEXT_W = 244                   # fheroes2::boxAreaWidthPx
HELP_TEXT_OFS_Y = 10                # textOffsetY (ui_dialog.cpp)
HELP_LINE_H = 16                    # высота строки FONT.ICN (как шаг статов ArmyInfo)


def compose_help_window(agg, ent, title, body):
    """Окно ПКМ-справки: рамка BUYBUILD по Dialog::NonFixedFrameBox (dialog_box.cpp:127:
    верх [4]+[0] h=99, середина [5]+[1] чанками ≤35 с crop y=10, низ [6]+[2] h=81;
    leftW=161, окно 306 шир.) + заголовок normalYellow (ремап YELLOW_TEXT_TABLE) + тело
    normalWhite, перенос по словам в 244px, построчный центр (Text::draw). Текстовая зона
    @ (39,64) от верха окна. Возврат (buf, W, H)."""
    fr = read_icn(agg_entry(agg, ent, "BUYBUILD.ICN"))
    parts = {}
    for i in (0, 1, 2, 4, 5, 6):
        h, e = fr[i]
        parts[i] = (decode_icn_indices(h, e), h["w"], h["h"])
    fnt = read_icn(agg_entry(agg, ent, "FONT.ICN"))
    SPACE = 6

    def tw(t):
        return sum(SPACE if c == " " else fnt[ord(c) - 32][0]["w"] for c in t)

    def wrap(t):
        words, lines, cur = t.split(" "), [], ""
        for wd in words:
            cand = wd if not cur else cur + " " + wd
            if not cur or tw(cand) <= HELP_TEXT_W:
                cur = cand
            else:
                lines.append(cur)
                cur = wd
        lines.append(cur)
        return lines

    tl = wrap(title)
    bl = wrap(body)
    head_h = len(tl) * HELP_LINE_H + HELP_TEXT_OFS_Y
    text_h = head_h + len(bl) * HELP_LINE_H + HELP_TEXT_OFS_Y
    middle = 0 if text_h <= 70 else text_h - 70
    left_w, W = 161, 306
    H = 99 + middle + 81
    cv = bytearray([TRANSPARENT]) * (W * H)

    def blit(part, dx, dy, crop_y=0, hh=None):
        src, sw, sh = part
        hh = sh - crop_y if hh is None else hh
        for yy in range(hh):
            for xx in range(sw):
                v = src[(crop_y + yy) * sw + xx]
                if v != TRANSPARENT and 0 <= dx + xx < W and 0 <= dy + yy < H:
                    cv[(dy + yy) * W + dx + xx] = v

    blit(parts[4], left_w - parts[4][1], 0)                 # верх-лево
    blit(parts[0], left_w, 0)                               # верх-право
    y = 99
    left = middle
    while left > 0:                                         # середины чанками ≤35 (crop y=10)
        chunk = min(35, left)
        blit(parts[5], left_w - parts[5][1], y, crop_y=10, hh=chunk)
        blit(parts[1], left_w, y, crop_y=10, hh=chunk)
        left -= chunk
        y += chunk
    blit(parts[6], left_w - parts[6][1], 99 + middle)       # низ-лево
    blit(parts[2], left_w, 99 + middle)                     # низ-право

    def draw_line(t, cx_center, ty, remap=None):
        cx = cx_center - tw(t) // 2
        for c in t:
            if c == " ":
                cx += SPACE
                continue
            gh, ge = fnt[ord(c) - 32]
            gi = decode_icn_indices(gh, ge)
            gw, gg, goy = gh["w"], gh["h"], gh.get("oy", 0)
            for yy in range(gg):
                py = ty + goy + yy
                if not (0 <= py < H):
                    continue
                for xx in range(gw):
                    v = gi[yy * gw + xx]
                    if v == TRANSPARENT:
                        continue
                    if remap is not None:
                        v = remap.get(v, v)
                    if 0 <= cx + xx < W:
                        cv[py * W + cx + xx] = v
            cx += gw

    ax, ay = 39, 64                                         # текстовая зона окна
    cxc = ax + HELP_TEXT_W // 2
    ty = ay + HELP_TEXT_OFS_Y
    for ln in tl:
        draw_line(ln, cxc, ty, remap=YELLOW_TEXT_TABLE)
        ty += HELP_LINE_H
    ty = ay + HELP_TEXT_OFS_Y + head_h
    for ln in bl:
        draw_line(ln, cxc, ty)
        ty += HELP_LINE_H
    return bytes(cv), W, H


def build_payload(palette, img, units, agg, ent):
    payload = bytearray()

    def put(raw: bytes) -> int:
        addr = BATTLE_RAMG_BASE + align(len(payload), 4)
        while BATTLE_RAMG_BASE + len(payload) < addr:
            payload.append(0)
        payload.extend(raw)
        return addr

    def put_sector(raw: bytes) -> int:
        """Выровнять на 512 = границу СЕКТОРА PAK (payload-entry сама на границе сектора) —
        кусок можно РЕстримить по сектору: sec = body_start + (addr−BASE)//512 (попап↔финал)."""
        addr = BATTLE_RAMG_BASE + align(len(payload), SECTOR)
        while BATTLE_RAMG_BASE + len(payload) < addr:
            payload.append(0)
        payload.extend(raw)
        return addr

    pal_addr = put(palette_argb4444_opaque(palette))
    # Палитра для ЮНИТОВ-спрайтов: как фоновая, но индекс 0 = ПРОЗРАЧНЫЙ (ARGB4444 0x0000),
    # иначе фон-бокс спрайта (индекс 0) рисуется непрозрачным чёрным поверх травы.
    unit_pal = bytearray(palette_argb4444_opaque(palette))
    unit_pal[0:2] = b"\x00\x00"
    unit_pal_addr = put(bytes(unit_pal))

    # Exact OpenHMM2 final-arena fade. Each stage is cumulative T^n and keeps
    # source index 0 transparent for the separately drawn troop sprites. The
    # compact 16-entry status palette fades anti-aliased FONT masks in lockstep.
    # Low byte #60 is intentional: base + 5 * 544 ends at low byte #00, letting
    # the Z80 state machine detect the end without a 16-bit comparison.
    while ((BATTLE_RAMG_BASE + len(payload)) & 0xFF) != 0x60:
        payload.append(0)
    fade_base = BATTLE_RAMG_BASE + len(payload)
    mapping = tuple(range(256))
    white_index = 10                  # normalWhite FONT colour in KB.PAL
    fade_stage_addrs = []
    for _ in range(BATTLE_RESULT_FADE_STEPS):
        mapping = tuple(RESULT_FADE_TRANSFORM_5[index] for index in mapping)
        arena_pal = bytearray(palette_argb4444_opaque([palette[index] for index in mapping]))
        arena_pal[0:2] = b"\x00\x00"
        stage_addr = put(bytes(arena_pal))
        fade_stage_addrs.append(stage_addr)

        white_index = RESULT_FADE_TRANSFORM_5[white_index]
        r, g, b = palette[white_index]
        rgb444 = ((r >> 4) << 8) | ((g >> 4) << 4) | (b >> 4)
        status_pal = bytearray()
        for alpha in range(16):
            value = ((alpha << 12) | rgb444) if alpha else 0
            status_pal += value.to_bytes(2, "little")
        status_addr = put(bytes(status_pal))
        assert status_addr == stage_addr + 512

    fade_end = BATTLE_RAMG_BASE + len(payload)
    assert fade_stage_addrs == [
        fade_base + i * BATTLE_RESULT_FADE_STAGE_STRIDE
        for i in range(BATTLE_RESULT_FADE_STEPS)
    ]
    assert (fade_base & 0xFF) == 0x60 and (fade_end & 0xFF) == 0
    assert (fade_base >> 16) == ((fade_end - 1) >> 16), "fade palettes cross a RAM_G 64K bank"
    fade_meta = {"base": fade_base, "end": fade_end, "stages": tuple(fade_stage_addrs)}

    # Цифры smallWhite (SMALFONT '0'-'9') предмасштабируем ×1.6 NEAREST:
    # FT812 рисует battle UI в 1024×768, а фоновый DigitTable/#079200 затёрт
    # выросшим battle payload. Реальные ширины глифов сохраняются в BattleCountDigitTab.
    sf_digits = read_icn(agg_entry(agg, ent, "SMALFONT.ICN"))
    from PIL import Image as _Img
    count_digits = []
    for dd in range(10):
        h, e = sf_digits[ord("0") - 32 + dd]
        digit = _Img.frombytes("L", (h["w"], h["h"]), bytes(decode_icn_indices(h, e)))
        digit = digit.resize((round(h["w"] * 1.6), round(h["h"] * 1.6)), _Img.NEAREST)
        dw, dh = digit.size
        count_digits.append((put(digit.tobytes()), dw, dh))

    # Exact unenchanted troop-count indicator (GetIndexIndicator == 10).
    # Dynamic sprites are rendered natively at 1024x768, so both the 20x11
    # TEXTBAR background and the smallWhite abbreviation suffix are baked at
    # the same x1.6 NEAREST scale as the monster frames.
    textbar = read_icn(agg_entry(agg, ent, "TEXTBAR.ICN"))
    cbh, cbe = textbar[10]
    assert (cbh["w"], cbh["h"]) == (20, 11)
    count_bar_img = _Img.frombytes(
        "L", (cbh["w"], cbh["h"]), bytes(decode_icn_indices(cbh, cbe))
    ).resize((round(cbh["w"] * 1.6), round(cbh["h"] * 1.6)), _Img.NEAREST)
    count_bar = (put(count_bar_img.tobytes()), *count_bar_img.size)

    kh, ke = sf_digits[ord("K") - 32]
    count_k_img = _Img.frombytes(
        "L", (kh["w"], kh["h"]), bytes(decode_icn_indices(kh, ke))
    ).resize((round(kh["w"] * 1.6), round(kh["h"] * 1.6)), _Img.NEAREST)
    count_k = (put(count_k_img.tobytes()), *count_k_img.size)

    # RedrawTroopCount positions the 20x11 bar relative to Position::GetRect(),
    # then applies the signed values stored at BIN offsets 235/239. Convert the
    # resulting top-left directly to our canonical cell foot anchor
    # (cell centre, cell bottom + CELL_Y_OFFSET). Order is [type][side], where
    # side 0 faces right and side 1 is reflected/faces left.
    count_offsets = []
    count_bin_offsets = []
    anchor_x = CELL_W // 2
    anchor_y = CELL_H + CELL_Y_OFFSET
    for unit in units:
        left = unit["info"]["troop_count_offset_left"]
        right = unit["info"]["troop_count_offset_right"]
        count_bin_offsets.append((left, right))
        normal = (CELL_W - 13 - anchor_x + left,
                  CELL_H - cbh["h"] - 9 - anchor_y)
        reflected = (-7 - anchor_x - right,
                     CELL_H - cbh["h"] - 21 - anchor_y)
        count_offsets.append((normal, reflected))
    assert tuple(count_bin_offsets) == ((0, -3), (3, 0), (6, 2), (3, 3))
    assert tuple(count_offsets) == (
        ((9, -11), (-26, -23)),
        ((12, -11), (-29, -23)),
        ((15, -11), (-31, -23)),
        ((12, -11), (-32, -23)),
    )
    evt_count_badge = {
        "bar": count_bar,
        "k": count_k,
        "offsets": tuple(count_offsets),
        "bin_offsets": tuple(count_bin_offsets),
    }

    # Exact pressed frames of the three persistent battle-panel buttons.
    # Released frames are baked into the background; these opaque TEXTBAR
    # frames are drawn only while a click capture remains inside its button.
    panel_pressed = []
    for frame, x, y in ((5, 0, 443), (7, 0, 461), (1, 591, 443)):
        h, e = textbar[frame]
        raw = bytes(decode_icn_indices(h, e))
        assert (h["w"], h["h"]) in ((49, 18), (49, 19), (49, 37))
        panel_pressed.append((put(raw), h["w"], h["h"], x, y))
    # Палитра гекс-тени: idx0 = прозрачный (0x0000), idx1 = полупрозрачный чёрный (A<<12).
    shadow_pal = bytearray(2 * 16)
    sval = SHADOW_ALPHA << 12          # ARGB4444: A=SHADOW_ALPHA, RGB=0 (чёрный)
    shadow_pal[2:4] = bytes((sval & 0xFF, sval >> 8))
    shadow_pal_addr = put(bytes(shadow_pal))
    hover_shadow_pal = bytearray(2 * 16)
    hval = HOVER_SHADOW_ALPHA << 12
    hover_shadow_pal[2:4] = bytes((hval & 0xFF, hval >> 8))
    hover_shadow_pal_addr = put(bytes(hover_shadow_pal))
    shadow_addr = put(make_hex_shadow_mask(1))   # 44×52 PALETTED4444 (index 0/1)
    # White silhouette; the exact Grass yellow/brown pulse is FT_COLOR_RGB.
    contour_pal = bytearray(2 * 256)
    for i in range(1, 256):
        contour_pal[i * 2] = 0xFF
        contour_pal[i * 2 + 1] = 0xFF
    contour_pal_addr = put(bytes(contour_pal))
    # Палитра статус-текста (антиалиас): idx i = БЕЛЫЙ с альфой i (ARGB4444 0xiFFF); idx0 прозрачен.
    status_pal = bytearray(2 * 256)
    for i in range(16):
        v = ((i << 12) | 0x0FFF) if i else 0
        status_pal[i * 2] = v & 0xFF
        status_pal[i * 2 + 1] = (v >> 8) & 0xFF
    status_pal_addr = put(bytes(status_pal))
    # Hover-подсказки — ЕДИНЫЙ шрифт статус-бара по оригиналу (battle_interface.cpp:1149/1158:
    # ОБЕ строки normalWhite = FONT.ICN) → FONT ×1.6 гладко, как строка событий. RAM_G позволяет
    # после тримленного атласа юнитов (−135КБ).
    status_msgs = []                              # только 3 длинные hover-строки кнопок
    for text in STATUS_BUTTON_MESSAGES:
        m, w, h = render_text_mask(agg, ent, text)
        status_msgs.append((put(m), w, h))
    turn_msgs = []                                # «Turn N» убран (battle-no-turn-n-label) — пусто
    # --- ФРАГМЕНТЫ СТРОКИ СОБЫТИЙ (fheroes2 RedrawActionAttackPart2, battle_interface.cpp:4157):
    #     «%{atk} do %{dmg} damage.» (+ при гибели « %{n} %{def} perish.»). idx = type×2 + (count==1). ---
    def bake(t):
        m, w, h = render_text_mask(agg, ent, t)
        return (put(m), w, h)

    evt = {
        "atk": [bake(t) for t in ("Peasants do ", "Peasant does ", "Archers do ", "Archer does ",
                                      "Sprites do ", "Sprite does ", "Dwarves do ", "Dwarf does ")],
        "dmg": bake(" damage."),
        "space": bake(" "),
        "perish": [bake(t) for t in (" Peasants perish.", " Peasant perishes.",
                                     " Archers perish.", " Archer perishes.",
                                     " Sprites perish.", " Sprite perishes.",
                                     " Dwarves perish.", " Dwarf perishes.")],
        "digit": [bake(str(d)) for d in range(10)],
        # --- СТРОКА ДВИЖЕНИЯ (fheroes2 RedrawActionMove, battle_interface.cpp:4448):
        #     «Moved %{monster}: from [%{src}] to [%{dst}].» где src/dst = «row+1, col+1».
        #     ЕДИНЫЙ шрифт статус-бара (normalWhite=FONT ×1.6, как события) — RAM_G позволяет
        #     после тримленного атласа юнитов. Дробим на узкие фрагменты (<255px). ---
        "mvhead": bake("Moved "),
        # GetName() = singular only for count==1; variant = type*2 + (count==1).
        # View/Shoot use GetMultiName() and therefore select the even (plural) variant.
        "mvname": [bake(t) for t in ("Peasants", "Peasant", "Archers", "Archer",
                                     "Sprites", "Sprite", "Dwarves", "Dwarf")],
        "mvfrom": bake(": from ["),
        "mvmid": bake("] to ["),
        "mvend": bake("]."),
        "comma": bake(", "),
        "turn": bake("Turn "),
        # Shoot-hover: «Shoot X (» + N + « shot(s) left)» (живой _shotsLeft, ориг. GetBattleCursor)
        "sh_head": [bake(t) for t in ("Shoot Peasants (", "Shoot Archers (",
                                      "Shoot Sprites (", "Shoot Dwarves (")],
        "sh_tail_pl": bake(" shots left)"),
        "sh_tail_sg": bake(" shot left)"),
        # Полевой hover: head + GetName/GetMultiName variant + optional suffix. Sprite — flying,
        # поэтому оригинал пишет «Fly Sprites here», а не «Move».
        "st_head": [bake(t) for t in ("Move ", "Fly ", "Attack ", "View ")],
        "st_here": bake(" here"),
        "st_info": bake(" info"),
        # Кнопка EXIT модального ArmyInfo (ЛКМ-вариант, Dialog::BUTTONS): VIEWARMY[3]=отжата,
        # [4]=нажата; кроп (2,0,w−2,h−1) как agg_image.cpp:1198 (своя тень не нужна — окно с тенью)
        "ai_exit": [_crop_icn_frame(agg, ent, "VIEWARMY.ICN", fr, put) for fr in (3, 4)],
        "panel_pressed": panel_pressed,
        "count_badge": evt_count_badge,
    }
    # Damage, movement coordinates and ArmyInfo use the exact same normalWhite
    # FONT masks. Keep one RAM_G copy and one 10×5 descriptor table.
    evt["ndigit"] = evt["digit"]
    (wdlg, wdw, wdh, wtexts, cas_atk_ly, cas_def_ly,
     wok, result_banner_xy) = compose_win_dialog(agg, ent)  # нейтральное окно итога БЕЗ текста/banner
    win_addr = put_sector(wdlg)
    wok_buf, wok_x, wok_y, wok_w, wok_h = wok
    win_dlg = (win_addr, wdw, wdh,
               (put(wok_buf), (BATTLE_W - wdw) // 2 + wok_x, (BATTLE_H - wdh) // 2 + wok_y,
                wok_w, wok_h))                     # НА ГРАНИЦЕ СЕКТОРА: область делится с ПКМ-попапом
                                              # ArmyInfo (попап стримится сюда, финал РЕстримится)
    # Цифры для ДИНАМИКИ попапа ArmyInfo (Count/Hit Points Left/Shots Left): FONT.ICN ×1.6
    # ГЛАДКО (антиалиас-маска, как статус-тексты) — рисуются со status_pal (белая с альфой),
    # transform 256. Статика попапа запечена в композит (растёт с окном согласованно).
    ai_digits = evt["digit"]                                # exact same FONT.ICN ×1.6 masks
    # --- Динамика окна НАСТРОЕК боя (композит окна — отдельная PAK-entry, см. main):
    #     иконки Speed CSPANEL[1]/[2] на bg-подложке (прозрачные пиксели кадра показывают фон
    #     окна — как restore→drawOptions в оригинале), OKAY pressed на подложке,
    #     строки «Speed: N» (SMALFONT ×1.6 антиалиас, рисуются status_pal) ---
    set_buf, set_w, set_h, set_meta = compose_battle_settings(agg, ent)
    csp = read_icn(agg_entry(agg, ent, "CSPANEL.ICN"))
    set_icons = []
    for fr in (1, 2):
        ih_, ie_ = csp[fr]
        pix = decode_icn_indices(ih_, ie_)
        iw_, ihh_ = ih_["w"], ih_["h"]
        cnv = bytearray(set_meta["speed_bg"])                # 65×65 фон под иконкой
        for yy in range(min(65, ihh_)):
            for xx in range(min(65, iw_)):
                v = pix[yy * iw_ + xx]
                if v != TRANSPARENT:
                    cnv[yy * 65 + xx] = v
        set_icons.append((put(bytes(cnv)), 65, 65))
    okh_, oke_ = read_icn(agg_entry(agg, ent, "SYSTEM.ICN"))[2]
    okp = decode_icn_indices(okh_, oke_)
    okw_, okhh_ = okh_["w"], okh_["h"]
    _, _, mow, moh = set_meta["okay"]
    cnv = bytearray(set_meta["okay_bg"])                     # подложка под pressed
    for yy in range(min(moh, okhh_)):
        for xx in range(min(mow, okw_)):
            v = okp[yy * okw_ + xx]
            if v != TRANSPARENT:
                cnv[yy * mow + xx] = v
    set_okay1 = (put(bytes(cnv)), mow, moh)
    set_vals = []
    for n in range(1, 11):
        m_, w_, h_ = render_text_mask(agg, ent, f"Speed: {n}", font="SMALFONT.ICN")
        set_vals.append((put(m_), w_, h_))
    set_dyn = {"icons": set_icons, "okay1": set_okay1, "vals": set_vals,
               "buf": set_buf, "W": set_w, "H": set_h, "meta": set_meta}
    # Потери (battle_dialogs.cpp:587 → drawSingleDetailedMonsterLine/drawMiniMonsters):
    # MONS32 и smallWhite скалируются вместе с логическим UI, поэтому иконы также
    # предмасштабируем ×1.6 NEAREST. dx/dy — точные смещения ветки !isCompact:
    # x=posX-w/2+sprite.x+2; y=cy+28-h+sprite.y.
    mons32 = read_icn(agg_entry(agg, ent, "MONS32.ICN"))
    casualty_icons = []
    for t in range(len(UNIT_TYPES)):                  # per ростер-тип; MONS32-индекс = monster id−1
        ih, ie = mons32[UNIT_MONID[t] - 1]
        icon = _Img.frombytes("L", (ih["w"], ih["h"]), bytes(decode_icn_indices(ih, ie)))
        icon = icon.resize((round(ih["w"] * 1.6), round(ih["h"] * 1.6)), _Img.NEAREST)
        iw, ihh = icon.size
        dx = round((-ih["w"] // 2 + ih.get("ox", 0) + 2) * 25.6)
        dy = round((28 - ih["h"] + ih.get("oy", 0)) * 25.6)
        casualty_icons.append((put(icon.tobytes()), iw, ihh, dx, dy))
    none_m, none_w, none_h = render_text_mask(agg, ent, "None", font="SMALFONT.ICN")  # ×1.6 бел., статус-пал.
    none_sprite = (put(none_m), none_w, none_h)
    # Стрела лучника: все 9 ARCH_MSL-углов getProjectileID, каждый в обеих
    # ориентациях. Пред-масштаб ×1.6 NEAREST (как поле/юниты), палитра юнитов.
    # render offset точно по RedrawMissileAnimation: X учитывает reflect,
    # Y для положительного угла привязан к нижней кромке ICN-кадра.
    arrow_sprites = []
    for frame, (_amh, _ame) in enumerate(read_icn(agg_entry(agg, ent, "ARCH_MSL.ICN"))[:9]):
        _abase = _Img.frombytes("L", (_amh["w"], _amh["h"]),
                                bytes(decode_icn_indices(_amh, _ame)))
        _asw, _ash = round(_amh["w"] * 1.6), round(_amh["h"] * 1.6)
        _ascaled = _abase.resize((_asw, _ash), _Img.NEAREST)
        for side in range(2):
            spr = _ascaled.transpose(_Img.FLIP_LEFT_RIGHT) if side else _ascaled
            rox = (-_amh["w"] - _amh.get("ox", 0)) if side else _amh.get("ox", 0)
            roy = (-_amh["h"] - _amh.get("oy", 0)) if frame < 4 else _amh.get("oy", 0)
            arrow_sprites.append((put(spr.tobytes()), _asw, _ash,
                                  round(rox * 25.6), round(roy * 25.6),
                                  round((_amh["w"] // 2) * 25.6),
                                  round((_amh["h"] // 2) * 25.6)))
    # Y линий потерь в vertex 1/16px (×1.6): wty = верх окна на экране 480 (ниже).
    # Жёлтая палитра заголовка победы (антиалиас): idx i = ЖЁЛТЫЙ (0x0FF0) с альфой i.
    yellow_pal = bytearray(2 * 256)
    for i in range(16):
        v = ((i << 12) | 0x0FF0) if i else 0
        yellow_pal[i * 2] = v & 0xFF
        yellow_pal[i * 2 + 1] = (v >> 8) & 0xFF
    yellow_pal_addr = put(bytes(yellow_pal))
    # Надписи окна — НАТИВНЫЕ спрайты (full-size антиалиас). Длинные строки БЬЁМ НА СЛОВА (каждое
    # < 255px — поле ширины байт), кладём подряд центрированно. y=(wty+ly)×1.6 в vertex 1/16px.
    wty = (480 - wdh) // 2
    cas_atk_vy = (wty + cas_atk_ly) * 256 // 10        # Y линий потерь (×1.6, 1/16px)
    cas_def_vy = (wty + cas_def_ly) * 256 // 10
    # Target center is Unit::GetCenterPoint for the STATIC frame, relative to our
    # canonical foot anchor: -1 + trunc(sprite.y()/2) logical pixels. C++ integer
    # division truncates negative odd offsets toward zero (e.g. -65/2 == -32).
    target_center_y = []
    for u in units:
        static_fr = u["seqs"]["STATIC"][0]
        target_center_y.append(round((-1 + int(u["frames"][static_fr][5] / 2)) * 25.6))
    casualties = (casualty_icons, none_sprite, cas_atk_vy, cas_def_vy, arrow_sprites,
                  units[1]["info"]["projectile_offsets"], target_center_y)
    win_texts = []
    for text, color, ly, font, result in wtexts:
        words = text.split(" ")
        sprites, total = [], 0
        for k, word in enumerate(words):
            t = word + (" " if k < len(words) - 1 else "")
            m, w, h = render_text_mask(agg, ent, t, font=font)
            sprites.append((m, w, h)); total += w
        sx = 512 - total // 2                         # центр по X (диалог центрирован)
        vy = (wty + ly) * 256 // 10
        for (m, w, h) in sprites:
            win_texts.append((put(m), w, h, 1 if color == "yellow" else 0, sx * 16, vy, result))
            sx += w
    top = img[: BATTLE_W * BATTLE_SPLIT]         # 640×240
    bot = img[BATTLE_W * BATTLE_SPLIT:]          # 640×240
    top_addr = put(top)
    bot_addr = put(bot)
    # Trimmed unit frames: one normal pixel blob per frame. Background/centre
    # groups are resident. Top/bottom action frames are addressed inside the
    # modal/result scratch and emitted as one separate PAK stream entry.
    anim_stream = bytearray()

    def put_anim(raw: bytes) -> int:
        addr = win_addr + align(len(anim_stream), 4)
        while win_addr + len(anim_stream) < addr:
            anim_stream.append(0)
        anim_stream.extend(raw)
        return addr

    # The result banner ping-pong buffers intentionally overwrite resident
    # action pixels after combat. Put every sacrificial resident frame first,
    # then STATIC/IDLE and only the final DEATH frame. Thus the modal result can
    # still render living stacks and corpses after both banner streams land.
    resident_action_base = BATTLE_RAMG_BASE + align(len(payload), SECTOR)
    while BATTLE_RAMG_BASE + len(payload) < resident_action_base:
        payload.append(0)

    persistent_groups = ("STATIC", "IDLE1", "IDLE2", "IDLE3")
    persistent_frames = []
    for u in units:
        keep = {frame for group in persistent_groups for frame in u["seqs"].get(group, ())}
        death = u["seqs"].get("DEATH", ())
        if death:
            keep.add(death[-1])
        persistent_frames.append(keep)

    unit_addr_by_frame = {}
    for unit_index, u in enumerate(units):
        streamed_extra = ACTION_CACHE_EXTRA_FRAMES.get(unit_index, set())
        assert streamed_extra.isdisjoint(persistent_frames[unit_index])
        assert streamed_extra.issubset(u["resident"])
        for frame in streamed_extra:
            owners = {group for group, sequence in u["seqs"].items() if frame in sequence}
            assert owners and owners.issubset({"ATTACK2", "ATTACK2_END"}), \
                f"streamed resident frame {unit_index}:{frame} escaped centre attack: {owners}"
        for frame in u["order"]:
            if (frame not in u["resident"] or frame in persistent_frames[unit_index]
                    or frame in streamed_extra):
                continue
            unit_addr_by_frame[(unit_index, frame)] = put(u["frames"][frame][0])

    ping0_addr = resident_action_base
    ping1_addr = resident_action_base + RESULT_BANNER_STRIDE
    ping_reserved_end = ping1_addr + RESULT_BANNER_STRIDE
    assert BATTLE_RAMG_BASE + len(payload) >= ping_reserved_end, \
        "resident action pixels do not cover both 223x125 result ping-pong buffers"

    # HMM2BATL.PAK owns RAM_G[0..payload), so the global cursor atlas at
    # #0E8000 is necessarily overwritten on battle entry. Keep the twelve
    # literal CMSECO ARGB4 frames battle-local in the sacrificial action region,
    # but above both result ping-pong buffers so they survive until scene exit.
    battle_cursor_base = BATTLE_RAMG_BASE + align(len(payload), 4)
    while BATTLE_RAMG_BASE + len(payload) < battle_cursor_base:
        payload.append(0)
    battle_cursor_offsets = []
    battle_cursor_icn = read_icn(agg_entry(agg, ent, "CMSECO.ICN"))
    for cursor_frame in BATTLE_CURSOR_FRAMES:
        header, encoded = battle_cursor_icn[cursor_frame]
        raw = decode_icn_sprite(header, encoded, palette)
        cursor_addr = put(raw)
        battle_cursor_offsets.append(cursor_addr - battle_cursor_base)
    battle_cursor_bytes = BATTLE_RAMG_BASE + len(payload) - battle_cursor_base
    assert battle_cursor_base >= ping_reserved_end, \
        "battle cursors must survive result ping-pong writes"
    assert battle_cursor_bytes == 10132, \
        f"unexpected packed CMSECO battle cursor size: {battle_cursor_bytes}"
    assert battle_cursor_offsets == [0, 800, 1628, 2780, 3176, 3516,
                                     4484, 5352, 6320, 7288, 8156, 9124]

    sacrificial_data_end = BATTLE_RAMG_BASE + len(payload)

    persistent_base = BATTLE_RAMG_BASE + align(len(payload), 4)
    for unit_index, u in enumerate(units):
        for frame in u["order"]:
            if frame not in persistent_frames[unit_index]:
                continue
            assert frame in u["resident"]
            unit_addr_by_frame[(unit_index, frame)] = put(u["frames"][frame][0])

    unit_addrs = []
    for unit_index, u in enumerate(units):
        rows = []
        streamed_extra = ACTION_CACHE_EXTRA_FRAMES.get(unit_index, set())
        for frame in u["order"]:
            if frame in u["resident"] and frame not in streamed_extra:
                rows.append(unit_addr_by_frame[(unit_index, frame)])
            else:
                rows.append(put_anim(u["frames"][frame][0]))
        unit_addrs.append(rows)

    for unit_index, u in enumerate(units):
        for frame in persistent_frames[unit_index]:
            assert unit_addr_by_frame[(unit_index, frame)] >= persistent_base
    assert len(anim_stream) <= wdw * wdh, \
        f"directional action cache {len(anim_stream)} exceeds modal scratch {wdw * wdh}"
    banner_x = (BATTLE_W - wdw) // 2 + result_banner_xy[0]
    banner_y = (BATTLE_H - wdh) // 2 + result_banner_xy[1]
    result_layout = {
        "ping": (ping0_addr, ping1_addr),
        "sacrificial_base": resident_action_base,
        "sacrificial_data_end": sacrificial_data_end,
        "ping_reserved_end": ping_reserved_end,
        "cursor_base": battle_cursor_base,
        "cursor_bytes": battle_cursor_bytes,
        "cursor_offsets": tuple(battle_cursor_offsets),
        "persistent_base": persistent_base,
        "x": banner_x,
        "y": banner_y,
    }
    assert len(payload) <= 1 << 20, \
        f"resident battle payload {len(payload)} exceeds FT812 1 MiB RAM_G"
    return (payload, pal_addr, unit_pal_addr, fade_meta, shadow_pal_addr, hover_shadow_pal_addr, shadow_addr, contour_pal_addr,
            status_pal_addr, status_msgs, turn_msgs, win_dlg, top_addr, bot_addr, unit_addrs, evt,
            yellow_pal_addr, win_texts, count_digits, casualties, ai_digits, set_dyn,
            bytes(anim_stream), result_layout)


def emit_inc(pal_addr, unit_pal_addr, fade_meta, shadow_pal_addr, hover_shadow_pal_addr, shadow_addr, contour_pal_addr,
             status_pal_addr, status_msgs, turn_msgs, win_dlg, top_addr, bot_addr, unit_addrs, evt,
             yellow_pal_addr, win_texts, count_digits, casualties, units, pak, ai, set_dyn,
             result_anim):
    L = []
    L.append("; Сгенерировано Source/Tools/battle_pack.py — экран боя (Grass, потоковый HMM2BATL.PAK).")
    L.append("                ifndef _HMM2_GENERATED_BATTLE_")
    L.append("                define _HMM2_GENERATED_BATTLE_")
    L.append("")
    L.append(f"BATTLE_PAL_RAMG      EQU #{pal_addr:06X}")
    L.append(f"BATTLE_TOP_RAMG      EQU #{top_addr:06X}")
    L.append(f"BATTLE_BOT_RAMG      EQU #{bot_addr:06X}")
    L.append(f"BATTLE_SHADOW_PAL_RAMG EQU #{shadow_pal_addr:06X}")
    L.append(f"BATTLE_HOVER_SHADOW_PAL_RAMG EQU #{hover_shadow_pal_addr:06X}")
    L.append(f"BATTLE_SHADOW_RAMG   EQU #{shadow_addr:06X}")
    L.append(f"BATTLE_CONTOUR_PAL_RAMG EQU #{contour_pal_addr:06X}")
    L.append(f"BATTLE_RESULT_FADE_PALETTE EQU {BATTLE_RESULT_FADE_PALETTE}")
    L.append(f"BATTLE_RESULT_FADE_STEPS EQU {BATTLE_RESULT_FADE_STEPS}")
    L.append(f"BATTLE_RESULT_FADE_DURATION_MS EQU {BATTLE_RESULT_FADE_DURATION_MS}")
    L.append(f"BATTLE_RESULT_FADE_STEP_MS EQU {BATTLE_RESULT_FADE_STEP_MS}")
    L.append(f"BATTLE_RESULT_FADE_STEP_TICKS EQU {BATTLE_RESULT_FADE_STEP_TICKS}")
    L.append(f"BATTLE_RESULT_FADE_STAGE_STRIDE EQU {BATTLE_RESULT_FADE_STAGE_STRIDE}")
    L.append(f"BATTLE_RESULT_FADE_PAL_RAMG EQU #{fade_meta['base']:06X}")
    L.append(f"BATTLE_RESULT_FADE_END_RAMG EQU #{fade_meta['end']:06X}")
    L.append("BATTLE_HEX_LUT_W EQU 45")
    L.append("BATTLE_HEX_LUT_H EQU 43")
    L.append("BATTLE_HEX_LUT_Y0 EQU 5")
    L.append("")
    L.append("Battle_DL:")
    L.append("                FT_CLEAR_COLOR_RGB 0, 0, 0")
    L.append("                FT_CLEAR 1, 1, 1")
    L.append("                FT_SCISSOR_XY 0, 0")
    L.append("                FT_SCISSOR_SIZE 1024, 768")
    L.append("                FT_COLOR_RGB 255, 255, 255")
    L.append("                FT_COLOR_A 255")
    L.append("                FT_BITMAP_HANDLE 0")
    L.append("                FT_CELL 0")
    L.append("                FT_BITMAP_TRANSFORM_A 160")
    L.append("                FT_BITMAP_TRANSFORM_B 0")    # СБРОС skew (протекает из adventure-флипа актёра;
    L.append("                FT_BITMAP_TRANSFORM_C 0")    #   ненулевой B → tex_x+=B·y/256 на строку = диагональный
    L.append("                FT_BITMAP_TRANSFORM_D 0")    #   перекос текста окна, копящийся по высоте. Как hiscores.asm)
    L.append("                FT_BITMAP_TRANSFORM_E 160")
    L.append("                FT_BITMAP_TRANSFORM_F 0")
    L.append("                FT_VERTEX_TRANSLATE_X 0")
    L.append("                FT_VERTEX_TRANSLATE_Y 0")
    L.append("                FT_BLEND_FUNC FT_SRC_ALPHA, FT_ONE_MINUS_SRC_ALPHA")
    L.append("                FT_BITMAP_LAYOUT_H 0, 0")
    L.append("                FT_BITMAP_SIZE_H 0, 0")
    L.append("Battle_DL_PaletteSource:")
    L.append("                FT_PALETTE_SOURCE BATTLE_PAL_RAMG")
    L.append("                FT_BEGIN FT_BITMAPS")
    _bot_h = BATTLE_H - BATTLE_SPLIT
    L.append("                FT_BITMAP_SOURCE BATTLE_TOP_RAMG")
    L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {BATTLE_W}, {BATTLE_SPLIT}")
    L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {BATTLE_W * 16 // 10}, {BATTLE_SPLIT * 16 // 10}")
    L.append("                FT_VERTEX2F 0, 0")
    L.append("                FT_BITMAP_SOURCE BATTLE_BOT_RAMG")
    L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {BATTLE_W}, {_bot_h}")
    L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {BATTLE_W * 16 // 10}, {_bot_h * 16 // 10}")
    L.append(f"                FT_VERTEX2F 0, {BATTLE_SPLIT * 256 // 10}")
    L.append("                FT_END")
    L.append("Battle_DL_SIZE EQU $ - Battle_DL")
    L.append("")
    # Cell top-left vertices are derived from GDBattleCellAnchor by Z80. The old
    # 99×8-byte table duplicated the anchor grid and exhausted the 16 KiB overlay.
    # --- ГЕКС-ТЕНЬ наведённой клетки (faithful, как fheroes2 _hexagonCursorShadow): спрайт-маска
    #     ×1.6 на клетке (top-left вычисляется из GDBattleCellAnchor). Под юнитами. ---
    L.append("Battle_Shadow_Pre_DL:")
    L.append("                FT_BITMAP_TRANSFORM_A 160")     # ×1.6 как фон
    L.append("                FT_BITMAP_TRANSFORM_E 160")
    L.append("                FT_PALETTE_SOURCE BATTLE_SHADOW_PAL_RAMG")
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append("                FT_BITMAP_SOURCE BATTLE_SHADOW_RAMG")
    L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {CELL_W}, {CELL_H}")
    L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {CELL_W * 16 // 10}, {CELL_H * 16 // 10}")
    L.append("Battle_Shadow_Pre_DL_SIZE EQU $ - Battle_Shadow_Pre_DL")
    L.append("Battle_HoverShadow_Palette_DL:")
    L.append("                FT_PALETTE_SOURCE BATTLE_HOVER_SHADOW_PAL_RAMG")
    L.append("Battle_HoverShadow_Palette_DL_SIZE EQU $ - Battle_HoverShadow_Palette_DL")
    L.append("Battle_Shadow_Post_DL:")
    L.append("                FT_END")
    L.append("Battle_Shadow_Post_DL_SIZE EQU $ - Battle_Shadow_Post_DL")
    L.append("")
    # --- Active-unit contour: white silhouette tinted by the Grass pulse,
    #     shifted by exactly one logical pixel (round(1*1.6*16)=26). ---
    L.append("Battle_Contour_Begin_DL:")
    L.append("                FT_BITMAP_TRANSFORM_A 160")
    L.append("                FT_BITMAP_TRANSFORM_E 160")
    L.append("                FT_PALETTE_SOURCE BATTLE_CONTOUR_PAL_RAMG")
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append("Battle_Contour_Begin_DL_SIZE EQU $ - Battle_Contour_Begin_DL")
    L.append("Battle_Contour_End_DL:")
    L.append("                FT_VERTEX_TRANSLATE_X 0")
    L.append("                FT_VERTEX_TRANSLATE_Y 0")
    L.append("                FT_END")
    L.append("                FT_COLOR_RGB 255, 255, 255")
    L.append("Battle_Contour_End_DL_SIZE EQU $ - Battle_Contour_End_DL")
    # Four one-logical-pixel silhouette shifts. Render_Battle copies
    # [смещение_i] + [вершина активного юнита] ×4.
    for i, (dx, dy) in enumerate([(26, 0), (-26, 0), (0, 26), (0, -26)]):
        L.append(f"Battle_Contour_Ofs{i}_DL:")
        L.append(f"                FT_VERTEX_TRANSLATE_X {dx}")
        L.append(f"                FT_VERTEX_TRANSLATE_Y {dy}")
    L.append("BATTLE_CONTOUR_OFS_SIZE EQU Battle_Contour_Ofs1_DL - Battle_Contour_Ofs0_DL")
    L.append("BattleContourOfsTab:")
    L.append("                DEFW Battle_Contour_Ofs0_DL, Battle_Contour_Ofs1_DL")
    L.append("                DEFW Battle_Contour_Ofs2_DL, Battle_Contour_Ofs3_DL")
    L.append("")
    # --- СТАТУС-СООБЩЕНИЯ панели (как fheroes2): ОБЕ строки normalWhite (FONT ×1.6 гладко,
    #     нативный блит). Готовые DL нужны только для трёх кнопок; полевые
    #     4-типные строки ASM собирает из узких EVT_ENTRY_SIZE-фрагментов ниже. ---
    L.append(f"BATTLE_STATUS_PAL_RAMG EQU #{status_pal_addr:06X}")
    L.append("Battle_Status_Begin_DL:")
    L.append("                FT_BITMAP_TRANSFORM_A 256   ; НАТИВНО (×1): ×1.6 NEAREST рвёт глифы (см. fonts-native-no-1p6-upscale)")
    L.append("                FT_BITMAP_TRANSFORM_E 256")
    L.append("Battle_Status_PaletteSource:")
    L.append("                FT_PALETTE_SOURCE BATTLE_STATUS_PAL_RAMG")
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append("Battle_Status_Begin_DL_SIZE EQU $ - Battle_Status_Begin_DL")
    L.append("Battle_ResultStatusPaletteSource:     ; bright override after the self-modified faded field palette")
    L.append("                FT_PALETTE_SOURCE BATTLE_STATUS_PAL_RAMG")
    L.append("Battle_ResultStatus_Begin_DL_SIZE EQU $ - Battle_Status_Begin_DL")
    L.append("Battle_Status_End_DL:")
    L.append("                FT_END")
    L.append("Battle_Status_End_DL_SIZE EQU $ - Battle_Status_End_DL")
    L.append("BattleStatusButtonPreTab:")
    L.append("                DEFW " + ", ".join(f"Battle_Status_Pre_{i}" for i in range(len(status_msgs))))
    for i, (addr, w, h) in enumerate(status_msgs):
        L.append(f"Battle_Status_Pre_{i}:")
        L.append(f"                FT_BITMAP_SOURCE #{addr:06X}")
        L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {w}, {h}")
        L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {w}, {h}")  # НАТИВНО (×1)
    L.append("BATTLE_STATUS_PRE_SIZE EQU Battle_Status_Pre_1 - Battle_Status_Pre_0")
    L.append("BattleStatusButtonVertTab:             ; Status::_lowerText at logical y=463, center X=512")
    for (addr, w, h) in status_msgs:
        lx = 512 - w // 2                            # физ-центр 320×1.6=512, минус полуширина маски
        L.append(f"                FT_VERTEX2F {lx * 16}, {463 * 256 // 10}")
    L.append(f"BATTLE_STATUS_BUTTON_COUNT EQU {len(status_msgs)}")
    L.append("")
    # («Turn N» УБРАН по правилу battle-no-turn-n-label: игрок в оригинале его в статус-баре
    #  НЕ видит — только события боя и hover-подсказки; msg==0 → пустая строка.)
    # --- ФРАГМЕНТЫ СТРОКИ СОБЫТИЙ: записи [lo,mid,hi,w,h] для Render_DrawSpriteEntry (перо ResPenX,
    #     нативный блит ×1, антиалиас-палитра статуса). Сборка строки — Battle_RenderEventLine. ---
    def ee(e):
        a, w, h = e
        return f"                DEFB #{a & 0xFF:02X}, #{(a >> 8) & 0xFF:02X}, #{(a >> 16) & 0xFF:02X}, {w}, {h}"
    # The complete immutable event/status descriptor block is copied once from
    # GlobalData into otherwise idle adventure path RAM. This recovers 265 bytes
    # from the 16 KiB battle overlay without adding per-glyph paging overhead.
    event_gd = ["GDBattleEventCache:                   ; copied to BATTLE_EVENT_CACHE on Battle_Enter"]

    def event_label(name, comment=""):
        gd_name = "GD" + name
        event_gd.append(f"{gd_name}:{comment}")
        L.append(f"{name} EQU BATTLE_EVENT_CACHE + ({gd_name} - GDBattleEventCache)")

    L.append("EVT_ENTRY_SIZE EQU 5")
    L.append("BATTLE_EVENT_CACHE EQU #4500          ; lower-RAM cache, adventure and battle are exclusive")
    event_label("BattleEvtAtkTab", "                       ; «<atk> do/does » idx=type×2+(count==1)")
    for e in evt["atk"]:
        event_gd.append(ee(e))
    event_label("BattleEvtDmgSfx", "                       ; « damage.»")
    event_gd.append(ee(evt["dmg"]))
    event_label("BattleEvtSpace", "                        ; « » (между damage. и числом гибели)")
    event_gd.append(ee(evt["space"]))
    event_label("BattleEvtPerishTab", "                    ; « <def> perish(es).» idx=type×2+(killed==1)")
    for e in evt["perish"]:
        event_gd.append(ee(e))
    event_label("BattleEvtDigitTab", "                     ; «0».. «9» (тот же шрифт, что слова)")
    for e in evt["digit"]:
        event_gd.append(ee(e))
    # --- ФРАГМЕНТЫ СТРОКИ ДВИЖЕНИЯ (Battle_RenderMoveLine): «Moved <m>: from [r, c] to [r, c].». ---
    event_label("BattleEvtMoveHead", "                     ; «Moved »")
    event_gd.append(ee(evt["mvhead"]))
    event_label("BattleEvtMoveNameTab", "                  ; GetName variant=type×2+(count==1), 4-type roster")
    for e in evt["mvname"]:
        event_gd.append(ee(e))
    event_label("BattleEvtMoveFrom", "                     ; «: from [»")
    event_gd.append(ee(evt["mvfrom"]))
    event_label("BattleEvtMoveMid", "                      ; «] to [»")
    event_gd.append(ee(evt["mvmid"]))
    event_label("BattleEvtMoveEnd", "                      ; «].»")
    event_gd.append(ee(evt["mvend"]))
    event_label("BattleEvtComma", "                        ; «, » (между row и col)")
    event_gd.append(ee(evt["comma"]))
    L.append("BattleEvtMoveDigitTab EQU BattleEvtDigitTab ; тот же normalWhite FONT ×1.6")
    # --- Shoot-hover С ЖИВЫМ остатком (GetBattleCursor: «Shoot X (%{count} shots left)») ---
    event_label("BattleShootHeadTab", "                    ; «Shoot <plural> (» idx=target.type, 4-type roster")
    for e in evt["sh_head"]:
        event_gd.append(ee(e))
    event_label("BattleShootTailPl", "                     ; « shots left)»")
    event_gd.append(ee(evt["sh_tail_pl"]))
    event_label("BattleShootTailSg", "                     ; « shot left)» (N==1)")
    event_gd.append(ee(evt["sh_tail_sg"]))
    event_label("BattleStatusHeadTab", "                   ; Move/Fly/Attack/View heads; name comes from MoveNameTab")
    for e in evt["st_head"]:
        event_gd.append(ee(e))
    event_label("BattleStatusHere", "                      ; « here»")
    event_gd.append(ee(evt["st_here"]))
    event_label("BattleStatusInfo", "                      ; « info»")
    event_gd.append(ee(evt["st_info"]))
    event_label("BattleTurnHead", "                        ; «Turn » for GetBattleCursor fallback")
    event_gd.append(ee(evt["turn"]))
    for index, (addr, w, h, x, y) in enumerate(evt["panel_pressed"]):
        gd_name = f"GDBattle_PanelPressed{index}_DL"
        event_gd.append(f"{gd_name}:                     ; TEXTBAR pressed frame in lower-RAM cache")
        event_gd.append("                FT_BEGIN FT_BITMAPS")
        event_gd.append(f"                FT_BITMAP_SOURCE #{addr:06X}")
        event_gd.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {w}, {h}")
        event_gd.append(
            f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {w * 16 // 10}, {h * 16 // 10}"
        )
        event_gd.append(f"                FT_VERTEX2F {x * 256 // 10}, {y * 256 // 10}")
        event_gd.append("                FT_END")
        L.append(f"Battle_PanelPressed{index}_DL EQU BATTLE_EVENT_CACHE + ({gd_name} - GDBattleEventCache)")
    L.append("BATTLE_PANEL_PRESSED_DL_SIZE EQU 24")
    L.append("BattlePanelPressedTab: DEFW Battle_PanelPressed0_DL, Battle_PanelPressed1_DL, Battle_PanelPressed2_DL")
    event_gd.append("GDBattleEventCacheEnd:")
    L.append("BATTLE_EVENT_CACHE_LEN EQU GDBattleEventCacheEnd - GDBattleEventCache")
    L.append("                ASSERT BATTLE_EVENT_CACHE_LEN > 256 && BATTLE_EVENT_CACHE_LEN < 512")
    L.append("")
    # --- НАДПИСИ ОКНА ИТОГА: нативные спрайты поверх ×1.6-диалога (не рвутся). Запись (10б):
    #     [lo,mid,hi,w,h] + палитра(0=белая/1=жёлтая) + vx(2) + vy(2). Рендер — Battle_RenderWinText. ---
    L.append(f"BATTLE_YELLOW_PAL_RAMG EQU #{yellow_pal_addr:06X}")
    L.append("Battle_WinTitle_Begin_DL:              ; пролог заголовка победы (жёлтая палитра, нативно)")
    L.append("                FT_BITMAP_TRANSFORM_A 256")
    L.append("                FT_BITMAP_TRANSFORM_E 256")
    L.append("                FT_PALETTE_SOURCE BATTLE_YELLOW_PAL_RAMG")
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append("Battle_WinTitle_Begin_DL_SIZE EQU $ - Battle_WinTitle_Begin_DL")
    # записи надписей — в GlobalData #91 (вынос: оверлей у потолка); чтение GData_ReadByte
    # в буфер BattleWinTextBuf (RenderWinText).
    L.append("WIN_TEXT_REC EQU 11")                  # +0..2 addr, +3 w, +4 h, +5 палитра, +6 vx, +8 vy, +10 результат
    L.append(f"BATTLE_WIN_TEXT_COUNT EQU {len(win_texts)}")
    seq_lines_wt = ["GDBattleWinTextTab:                     ; записи надписей окна итога (11Б)"]
    for (addr, w, h, ye, vx, vy, result) in win_texts:
        seq_lines_wt.append(f"                DEFB #{addr & 0xFF:02X}, #{(addr >> 8) & 0xFF:02X}, "
                            f"#{(addr >> 16) & 0xFF:02X}, {w}, {h}, {ye}")
        seq_lines_wt.append(f"                DEFW {vx}, {vy}")
        seq_lines_wt.append(f"                DEFB {result}      ; видимость: 0=всегда, 1=победа, 2=поражение")
    L.append("")
    # --- ОКНО ИТОГА (faithful, как fheroes2 DialogBattleSummary): WINLOSE рамка + баннер,
    #     центрировано ×1.6, палитра юнитов (idx0 прозрачный → поле видно вокруг окна). ---
    wda, wdw, wdh, win_ok = win_dlg
    wlx, wty = (640 - wdw) // 2, (480 - wdh) // 2
    L.append(f"BATTLE_WIN_DLG_RAMG EQU #{wda:06X}")
    ndw, ndh = wdw * 16 // 10, wdh * 16 // 10        # native размер ×1.6 (>511 → нужны старшие биты!)
    L.append("Battle_WinDlg_DL:")
    L.append("                FT_BITMAP_TRANSFORM_A 160")
    L.append("                FT_BITMAP_TRANSFORM_E 160")
    L.append("                FT_BITMAP_LAYOUT_H 0, 0")
    L.append(f"                FT_BITMAP_SIZE_H {ndw}, {ndh}")   # старшие биты ширины/высоты (>511)
    L.append("                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG")
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append("                FT_BITMAP_SOURCE BATTLE_WIN_DLG_RAMG")
    L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {wdw}, {wdh}")
    L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {ndw}, {ndh}")
    L.append(f"                FT_VERTEX2F {wlx * 256 // 10}, {wty * 256 // 10}")
    L.append("                FT_BITMAP_SIZE_H 0, 0")            # сброс старших бит (иначе курсор/др. поедут)
    L.append("                FT_END")
    L.append("Battle_WinDlg_DL_SIZE EQU $ - Battle_WinDlg_DL")
    oka, okx, oky, okw, okh = win_ok
    L.append("Battle_WinOkayPressed_DL:             ; SYSTEM[2] over restored button background")
    L.append("                FT_BITMAP_TRANSFORM_A 160")
    L.append("                FT_BITMAP_TRANSFORM_C 0")
    L.append("                FT_BITMAP_TRANSFORM_E 160")
    L.append("Battle_WinDlg_PaletteSource:")
    L.append("                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG")
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append(f"                FT_BITMAP_SOURCE #{oka:06X}")
    L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {okw}, {okh}")
    L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {okw * 16 // 10}, {okh * 16 // 10}")
    L.append(f"                FT_VERTEX2F {okx * 256 // 10}, {oky * 256 // 10}")
    L.append("                FT_END")
    L.append("Battle_WinOkayPressed_DL_SIZE EQU $ - Battle_WinOkayPressed_DL")
    L.append("BattleResultOkRect:                   ; logical 640x480 hit rectangle")
    L.append(f"                DEFW {okx}, {okx + okw}, {oky}, {oky + okh}")
    L.append("")
    # --- RESULT ANIMATION: 101 independent 223x125 PAK entries. Contiguous
    # sectors are streamed alternately into two sacrificial resident-action
    # buffers, then one of the two DL fragments is drawn over the neutral dialog.
    rlayout = result_anim["layout"]
    sequences = result_anim["sequences"]
    result_starts = result_anim["result_starts"]
    frame_sectors = result_anim["frame_sectors"]
    assert len(frame_sectors) == 101 and len(sequences) == 4
    assert result_starts == {1: 0, 2: 1}
    assert all(
        right - left == RESULT_BANNER_STRIDE // SECTOR
        for left, right in zip(frame_sectors, frame_sectors[1:])
    )
    ping0, ping1 = rlayout["ping"]
    assert ping0 % SECTOR == 0 and ping1 - ping0 == RESULT_BANNER_STRIDE
    label_by_icn = {
        "WINCMBT.ICN": "Win",
        "CMBTLOS1.ICN": "Lose1",
        "CMBTLOS2.ICN": "Lose2",
        "CMBTLOS3.ICN": "Lose3",
    }

    L.append("; OpenHMM2 DialogBattleSummary result animation; each PAK entry is self-contained")
    L.append(f"BATTLE_RESULT_ANIM_DELAY_MS EQU {RESULT_ANIMATION_DELAY_MS}")
    L.append(f"BATTLE_RESULT_ANIM_FRAME_COUNT EQU {len(frame_sectors)}")
    L.append(f"BATTLE_RESULT_ANIM_SEQ_COUNT EQU {len(sequences)}")
    L.append("BATTLE_RESULT_ANIM_SEQ_REC EQU 0       ; zero-byte EQU metadata; flat sectors are contiguous")
    L.append(f"BATTLE_RESULT_BANNER_W EQU {RESULT_BANNER_W}")
    L.append(f"BATTLE_RESULT_BANNER_H EQU {RESULT_BANNER_H}")
    L.append(f"BATTLE_RESULT_BANNER_BYTES EQU {RESULT_BANNER_BYTES}")
    L.append(f"BATTLE_RESULT_BANNER_SECTORS EQU {RESULT_BANNER_STRIDE // SECTOR}")
    L.append(f"BATTLE_RESULT_ANIM_FIRST_SEC EQU {frame_sectors[0]}")
    L.append(f"BATTLE_RESULT_PING0_RAMG EQU #{ping0:06X}")
    L.append(f"BATTLE_RESULT_PING1_RAMG EQU #{ping1:06X}")
    L.append(f"BATTLE_RESULT_SACRIFICIAL_BASE EQU #{rlayout['sacrificial_base']:06X}")
    L.append(f"BATTLE_RESULT_SACRIFICIAL_DATA_END EQU #{rlayout['sacrificial_data_end']:06X}")
    L.append(f"BATTLE_RESULT_PING_RESERVED_END EQU #{rlayout['ping_reserved_end']:06X}")
    L.append(f"BATTLE_CURSOR_RAMG_BASE EQU #{rlayout['cursor_base']:06X}")
    L.append(f"BATTLE_CURSOR_RAMG_BYTES EQU {rlayout['cursor_bytes']}")
    L.append(f"BATTLE_RESULT_PERSISTENT_BASE EQU #{rlayout['persistent_base']:06X}")
    # Flat aliases consumed by the compact runtime state machine. The richer
    # per-sequence tables below remain the auditable source of these boundaries.
    victory_count = sequences[0]["count"]
    loss_base = victory_count
    loss_loop_base = loss_base + sequences[1]["count"] + sequences[2]["count"]
    L.append("BATTLE_RESULT_ANIM_SEC EQU BATTLE_RESULT_ANIM_FIRST_SEC")
    L.append("BATTLE_RESULT_ANIM_SECTORS EQU BATTLE_RESULT_BANNER_SECTORS")
    L.append("BATTLE_RESULT_ANIM_RAMG0 EQU BATTLE_RESULT_PING0_RAMG")
    L.append("BATTLE_RESULT_ANIM_RAMG1 EQU BATTLE_RESULT_PING1_RAMG")
    L.append("BATTLE_RESULT_VICTORY_BASE EQU 0")
    L.append(f"BATTLE_RESULT_VICTORY_END EQU {victory_count}       ; exclusive")
    L.append(f"BATTLE_RESULT_LOSS_BASE EQU {loss_base}")
    L.append(
        f"BATTLE_RESULT_LOSS_LOOP_BASE EQU {loss_loop_base}"
        "   ; CMBTLOS3.ICN visible frames 1..22 loop"
    )
    L.append(f"BATTLE_RESULT_ANIM_COUNT EQU {len(frame_sectors)}")
    L.append("; Zero-byte per-sequence audit metadata; sectors are contiguous base + flat*55")
    for sequence_index, sequence in enumerate(sequences):
        label = label_by_icn[sequence["icn"]]
        next_sequence = sequence_index if sequence["loop"] else sequence_index + 1
        assert next_sequence < len(sequences)
        sectors = sequence["sectors"]
        assert len(sectors) == sequence["count"]
        L.append(
            f"BattleResultAnim{label}FirstSec EQU {sectors[0]}   ; {sequence['icn']} "
            f"visible frames {sequence['first']}..{sequence['last']} "
            f"{'loop' if sequence['loop'] else 'once'}"
        )
        L.append(f"BattleResultAnim{label}FrameCount EQU {sequence['count']}")
        L.append(f"BattleResultAnim{label}NextSeq EQU {next_sequence}")

    banner_out_w = RESULT_BANNER_W * 16 // 10
    banner_out_h = RESULT_BANNER_H * 16 // 10
    L.append("Battle_ResultAnim_Pre_DL:             ; WinDlg immediately before it owns transform/palette")
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {RESULT_BANNER_W}, {RESULT_BANNER_H}")
    L.append(
        f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, "
        f"{banner_out_w}, {banner_out_h}"
    )
    L.append("Battle_ResultAnim_Pre_DL_SIZE EQU $ - Battle_ResultAnim_Pre_DL")
    for ping_index, ping_addr in enumerate((ping0, ping1)):
        L.append(f"Battle_ResultAnimSrc{ping_index}_DL:")
        L.append(f"                FT_BITMAP_SOURCE #{ping_addr:06X}")
        if ping_index == 0:
            L.append("BATTLE_RESULT_ANIM_SRC_DL_SIZE EQU $ - Battle_ResultAnimSrc0_DL")
    L.append("Battle_ResultAnim_Post_DL:")
    L.append(f"                FT_VERTEX2F {rlayout['x'] * 256 // 10}, {rlayout['y'] * 256 // 10}")
    L.append("                FT_END")
    L.append("Battle_ResultAnim_Post_DL_SIZE EQU $ - Battle_ResultAnim_Post_DL")
    L.append("")
    # --- ДИНАМИЧЕСКИЕ ЮНИТЫ: BEGIN/END + per-variant префикс (SOURCE/LAYOUT/SIZE) + вершины
    #     per-type (спрайт top-left @ ячейке) + таблица состояния {тип,cell,side}. ---
    L.append(f"BATTLE_UNIT_PAL_RAMG EQU #{unit_pal_addr:06X}")
    L.append("Battle_Units_Begin_DL:")
    L.append("Battle_Units_PaletteSource:")
    L.append("                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG")   # прозрачная палитра юнитов (idx0=alpha0)
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append("Battle_Units_Begin_DL_SIZE EQU $ - Battle_Units_Begin_DL")
    L.append("Battle_Units_End_DL:")
    L.append("                FT_BITMAP_TRANSFORM_A 160")
    L.append("                FT_BITMAP_TRANSFORM_C 0")
    L.append("                FT_END")
    L.append("Battle_Units_End_DL_SIZE EQU $ - Battle_Units_End_DL")
    # ★FAITHFUL-АНИМАЦИЯ (BIN): тримленные per-кадр DL-фрагменты + смещения от якоря клетки +
    #   последовательности групп + тайминги оригинала (см. шапку файла).
    NG = len(ANIM_GROUPS)
    L.append(f"BATTLE_NGROUPS EQU {NG}")
    for gi, g in enumerate(ANIM_GROUPS):
        L.append(f"BATTLE_GRP_{g} EQU {gi}")
    L.append("Battle_Unit_NormalXform_DL:")
    L.append("                FT_BITMAP_TRANSFORM_A 160")
    L.append("                FT_BITMAP_TRANSFORM_C 0")
    L.append("Battle_Unit_NormalXform_DL_SIZE EQU $ - Battle_Unit_NormalXform_DL")
    L.append("BattleFrameDescTab:                     ; [type] → compact 7-byte descriptors in #91")
    L.append("                DEFW " + ", ".join(f"GDBattleFrameDesc{t}" for t in range(len(units))))
    frame_desc_lines = []
    for t, u in enumerate(units):
        frame_desc_lines.append(f"GDBattleFrameDesc{t}:                  ; addr24,srcW,srcH,outW,outH × frames")
        for fr in u["order"]:
            addr = unit_addrs[t][u["slot"][fr]]
            _b, _m, w, h, _ox, _oy = u["frames"][fr]
            assert w < 128 and h < 256, "unit frame dimensions must fit reflection decoder"
            sw, sh = w * 16 // 10, h * 16 // 10
            assert sw < 256 and sh < 256
            frame_desc_lines.append(
                f"                DEFB #{addr & 0xFF:02X}, #{(addr >> 8) & 0xFF:02X}, #{addr >> 16:02X}, "
                f"{w}, {h}, {sw}, {sh}   ; ICN {fr}")
    # Смещение кадра от якоря (vertex 1/16 физ.px, знаковое): GetTroopPosition (battle_interface.cpp:502):
    #   x = ox (side0) / 1−w−ox (side1, reflect); y = oy. Якорь = (центр клетки, низ клетки−9).
    # ДАННЫЕ — в GlobalData #91 (вынос: оверлей у потолка); указатели-таблица в оверлее (#91-адреса).
    L.append("BattleFrameOfsTab:                      ; [вариант] → &GD-таблицы (ofsX,ofsY)×кадры в #91")
    L.append("                DEFW " + ", ".join(
        f"GDBattleFrameOfs{t}_{s}" for t in range(len(units)) for s in range(2)))
    frameofs_lines = []
    for t, u in enumerate(units):
        for s in range(2):
            frameofs_lines.append(f"GDBattleFrameOfs{t}_{s}:                ; (ofsX,ofsY) DEFW ×кадры (4Б/кадр)")
            for fr in u["order"]:
                _b, _m, w, h, ox, oy = u["frames"][fr]
                lx = (1 - w - ox) if s else ox
                frameofs_lines.append(f"                DEFW {round(lx * 25.6)}, {round(oy * 25.6)}   ; ICN {fr}")
    # якоря клеток — в GlobalData #91 (вынос: оверлей боя у потолка); доступ Battle_CellAnchorAddr
    anchor_lines = frameofs_lines + [
        "GDBattleCellAnchor:                     ; 99 × (ax,ay) DEFW — якорь спрайта клетки"]
    for idx in range(WIDTH_IN_CELLS * 9):
        row, col = idx // WIDTH_IN_CELLS, idx % WIDTH_IN_CELLS
        px = CELL_OX - (CELL_W // 2 if row % 2 else 0) + CELL_W * col
        py = CELL_OY + ROW_STEP * row
        anchor_lines.append(f"                DEFW {round((px + CELL_W / 2) * 25.6)}, "
                            f"{round((py + CELL_H + CELL_Y_OFFSET) * 25.6)}")
    # Последовательности групп: [type*NGROUPS+грп] → DEFW seq {DEFB len, слоты...}; 0 = группы нет.
    # ДАННЫЕ — в GlobalData #91 (вынос: оверлей у потолка); указатели (#91-адреса) в оверлее,
    # чтение Battle_SeqLen/SeqSlot через GData_ReadByte.
    # ★BattleSeqPtrTab вынесен в #91 (бюджет оверлея #A8 16KB при 4 типах): указатели рядом с
    # данными GDBattleSeq*; Battle_SeqAddr читает 2Б через GData_ReadByte.
    seqptr_lines = ["BattleSeqPtrTab:                        ; #91: [type*NGROUPS+грп]→DEFW (вынос из оверлея)"]
    for t, u in enumerate(units):
        seqptr_lines.append("                DEFW " + ", ".join(
            (f"GDBattleSeq{t}_{g}" if g in u["seqs"] else "0") for g in ANIM_GROUPS))
    seq_lines = []
    for t, u in enumerate(units):
        for g in ANIM_GROUPS:
            if g in u["seqs"]:
                slots = [u["slot"][f] for f in u["seqs"][g]]
                seq_lines.append(f"GDBattleSeq{t}_{g}: DEFB {len(slots)}, " + ", ".join(map(str, slots)))
    # --- Тайминги (в кадрах @48.83Гц): БАЗА BIN = BattleSpeed 4 (дефолт fheroes2). Per-speed
    #     наборы по Game::ApplyBattleSpeed (game_delays.cpp:224): k(s)=(10−s)/6, s=10 → 1/18;
    #     мс-величина ×k ДО деления на кадры (как ApplyBattleSpeed(...)/animationLength). ---
    def _speed_k(s):
        return (10 - s) / 6.0 if s < 10 else 1.0 / 18.0

    def _timings(k):
        def _ticks(ms):
            return max(1, round(ms * k / FRAME_MS))
        a_t = _ticks(BATTLE_FRAME_DELAY_MS)
        mv_t, sh_t, dd_t, wc_t, at_t = [], [], [], [], []
        for u in units:
            info, seqs = u["info"], u["seqs"]
            # ★урезанный юнит (враг STATIC+DEATH) не имеет MOVE_MAIN/ATTACK2/SHOOT2 → .get + fallback
            # (эти анимации всё равно падают в STATIC в Battle_SeqSlot; тайминг = 1 тик, чтобы не 0).
            mv_t.append(_ticks(info["move_ms"] / max(1, len(seqs.get("MOVE_MAIN", [])))))
            st = _ticks(info["shoot_ms"] / len(seqs["SHOOT2"])) if "SHOOT2" in seqs else a_t
            sh_t.append(st)
            dd_t.append(min(255, max(1, len(seqs.get("DEATH", []))) * a_t))
            wu = len(seqs.get("WINCE_UP", [])) * a_t
            wc_t.append((wu, min(255, wu + len(seqs.get("WINCE_END", [])) * a_t)))
            dirs = []
            for d in (1, 2, 3):
                mp = max(1, len(seqs.get(f"ATTACK{d}", []))) * a_t
                mtot = mp + len(seqs.get(f"ATTACK{d}_END", [])) * a_t
                if f"SHOOT{d}" in seqs:
                    dst = _ticks(info["shoot_ms"] / max(1, len(seqs[f"SHOOT{d}"])))
                    sp = len(seqs[f"SHOOT{d}"]) * dst
                    stot = sp + len(seqs.get(f"SHOOT{d}_END", [])) * dst
                else:
                    sp, stot = mp, mtot
                dirs.append((mp, min(255, mtot), sp, min(255, stot)))
            at_t.append(dirs)
        vel = min(255, max(1, round(48 / k)))                 # 48 в-ед/тик @ k=1 → дефолт бит-в-бит
        arrow = _ticks(40)                                    # BATTLE_MISSILE_DELAY, 40 ms @ speed4
        return a_t, mv_t, sh_t, dd_t, wc_t, at_t, vel, arrow

    anim_t, move_t, shoot_t, death_d, wince_tim, atk_tim, _dvel, _darw = _timings(1.0)
    idle_bounds, idle_thr, static_slot, corpse_slot = [], [], [], []
    for t, u in enumerate(units):
        info, seqs = u["info"], u["seqs"]
        delay_ms = info["idle_delay_ms"]
        idle_bounds.append((int(delay_ms * 0.75), int(delay_ms * 1.25)))
        pr = info["idle_priorities"][:3]
        weights = [int(p * 100) for p in pr]          # C++ uint(float*100): Dwarf=30,44,25
        acc, thr = 0, []
        for weight in weights[:-1]:
            acc += weight
            thr.append(min(255, round(acc * 256 / 100)))
        while len(thr) < 2:
            thr.append(255)
        idle_thr.append((len(pr), thr[0], thr[1], tuple(weights)))
        static_slot.append(u["slot"][seqs["STATIC"][0]])
        # труп = последний DEATH-кадр; урезанный юнит (враг STATIC-only) → STATIC как «труп»
        corpse_fr = seqs["DEATH"][-1] if "DEATH" in seqs else seqs["STATIC"][0]
        corpse_slot.append(u["slot"][corpse_fr])
    L.append("; --- РАБОЧИЕ тик-таблицы: 21 байт ПОДРЯД (layout = набор BattleSpeedSets);")
    L.append(";     Battle_ApplySpeed копирует сюда набор выбранной скорости (LDIR 21) ---")
    L.append(f"BattleAnimTicks:     DEFB {anim_t}          ; BATTLE_FRAME_DELAY (120мс @ speed4)")
    L.append("BattleMoveTickTab:   DEFB " + ", ".join(map(str, move_t)) + "   ; тиков/кадр MOVE_MAIN (moveSpeed/8)")
    L.append("BattleShootTickTab:  DEFB " + ", ".join(map(str, shoot_t)) + "   ; тиков/кадр SHOOT (shootSpeed/len)")
    L.append("BattleDeathTicksTab: DEFB " + ", ".join(map(str, death_d)) + " ; длительность смерти (len(DEATH)×тик)")
    L.append("BattleWinceTimTab:                      ; [type] → DEFB up_тиков, всего_тиков")
    for wu, wt in wince_tim:
        L.append(f"                DEFB {wu}, {wt}")
    L.append("BattleAtkTimTab:                        ; [type][top/front/bottom] → melee/shoot peak,total")
    for dirs in atk_tim:
        for mp, mtot, sp, stot in dirs:
            L.append(f"                DEFB {mp}, {mtot}, {sp}, {stot}")
    L.append(f"BattleMoveVel:       DEFB {_dvel}         ; vertex-ед/тик (клетка 44px ≈ 23 тика @ speed4)")
    L.append(f"BattleMissileTick:   DEFB {_darw}         ; тиков на точку projectile (40ms @ speed4)")
    L.append("BattleIdleFrameTicks: DEFB 8            ; BATTLE_IDLE_DELAY 160ms @ speed4")
    L.append("BattleIdleDelayMs:   DEFB 160          ; subtraction quantum for millisecond deadlines")
    _speed_set_len = 5 + 17 * len(units)                # prior row + idle frame ticks + idle ms
    L.append(f"BATTLE_SPEED_SET_LEN EQU {_speed_set_len}")
    # выносы боя в GlobalData #91 (оверлей боя у потолка 16К); чтение GData_ReadByte
    LS = ["; ==== АВТОГЕНЕРАЦИЯ battle_pack.py — НЕ ПРАВИТЬ (выносы боя в GlobalData #91) ====",
          "; Battle_ApplySpeed copies through BattleIdleDelayMs.",
          "GDBattleSpeedSets:                      ; [speed−1], action timing + exact idle poll"]
    for s in range(1, 11):
        a, mv, sh, dd, wc, at, vl, ar = _timings(_speed_k(s))
        idle_ms = int(150 * (28 - s) / 22.5)
        idle_ticks = max(1, round(idle_ms / FRAME_MS))
        row = ([a] + mv + sh + dd + [b for p in wc for b in p]
               + [b for dirs in at for q in dirs for b in q] + [vl, ar, idle_ticks, idle_ms])
        assert len(row) == _speed_set_len
        LS.append("                DEFB " + ", ".join(map(str, row)) + f"   ; speed {s}")
    hex_direction_lut = make_hex_direction_lut()
    hex_lut_lines = [
        "GDBattleHexDirLut:                    ; exact Cell::GetTriangleDirection, y=5..47, x=0..44"
    ]
    for row in range(43):
        values = hex_direction_lut[row * 45:(row + 1) * 45]
        hex_lut_lines.append("                DEFB " + ", ".join(
            "#FF" if value == 0xFF else str(value) for value in values))

    LS.extend(frame_desc_lines)                              # compact frame descriptors (read via GData_ReadByte)
    LS.extend(anchor_lines)
    LS.extend(hex_lut_lines)                                # exact octagonal hit-test + sword direction
    LS.extend(seqptr_lines)                                 # ★указатели SeqPtrTab (вынос из оверлея в #91)
    LS.extend(seq_lines)                                    # seq-последовательности групп (тоже #91)
    LS.extend(seq_lines_wt)                                 # записи надписей окна итога (тоже #91)
    LS.extend(event_gd)                                     # copied once to lower RAM at battle entry
    LS.append("GDBattleIdleWaitBoundsTab:              ; [type] inclusive min,max milliseconds")
    for minimum, maximum in idle_bounds:
        LS.append(f"                DEFW {minimum}, {maximum}")
    LS.append("GDBattleContourColorTab:                ; Grass pulse, FT_COLOR_RGB commands")
    for command in (0x04F4E08C, 0x04E4C814, 0x04C8A018, 0x049C7010,
                    0x04744408, 0x049C7010, 0x04C8A018, 0x04E4C814):
        LS.append(f"                DEFD #{command:08X}")
    L.append("BattleIdleThreshTab:                    ; [type] → DEFB n_вариантов, порог1, порог2 (rand8)")
    for n, t1, t2, weights in idle_thr:
        L.append(f"                DEFB {n}, {t1}, {t2}       ; weights {','.join(map(str, weights))}")
    L.append("BattleStaticSlotTab: DEFB " + ", ".join(map(str, static_slot)) + "     ; слот кадра стойки")
    L.append("BattleCorpseSlotTab: DEFB " + ", ".join(map(str, corpse_slot)) + "   ; слот трупа (посл. DEATH)")
    # OpenHMM2 diagonal walking halves the horizontal ICN motion and advances
    # Y by the frame midpoint. Values below are exact for the four current BINs.
    move_diag_x = (
        (0, 2, 4, 8, 10, 12, 16, 19),
        (0, 2, 5, 9, 10, 13, 17, 20),              # Archer: Open adds 1 before C++ /2
        (0, 0, 0, 0, 0, 0, 0, 0),                  # Sprite uses flight geometry
        (1, 4, 5, 9, 13, 15, 17, 22),              # Dwarf: Open adds 3 before C++ /2
    )
    move_diag_y = (2, 7, 13, 18, 23, 28, 34, 39)
    move_gd = ["GDBattleMoveDiagXTab:                  ; [type][MOVE frame] half-X correction, vertex"]
    for row in move_diag_x:
        move_gd.append("                DEFW " + ", ".join(str(round(v * 25.6)) for v in row))
    move_gd.append("GDBattleMoveDiagYTab:                  ; MOVE frame midpoint Y, vertex")
    move_gd.append("                DEFW " + ", ".join(str(round(v * 25.6)) for v in move_diag_y))
    LS.extend(move_gd)
    L.append("BATTLE_SPRITE_FLIGHT_STEP EQU 91       ; round(57 logical px * 1.6), physical px")
    # --- СЧЁТЧИКИ ОТРЯДОВ (exact RedrawTroopCount): TEXTBAR[10] +
    #     abbreviateNumber(count) шрифтом smallWhite. ---
    count_badge = evt["count_badge"]
    count_bar_addr, count_bar_w, count_bar_h = count_badge["bar"]
    count_k_addr, count_k_w, count_k_h = count_badge["k"]
    L.append(f"BATTLE_COUNT_BAR_LOGICAL_W EQU 20")
    L.append(f"BATTLE_COUNT_BAR_LOGICAL_H EQU 11")
    L.append(f"BATTLE_COUNT_BAR_W EQU {count_bar_w}        ; TEXTBAR[10] x1.6 NEAREST")
    L.append(f"BATTLE_COUNT_BAR_H EQU {count_bar_h}")
    L.append("BATTLE_COUNT_TEXT_CX EQU 256       ; +10 logical px, FT vertex (1/16 physical px)")
    L.append("BATTLE_COUNT_TEXT_DY EQU 51        ; +2 logical px, FT vertex (1/16 physical px)")
    L.append("BATTLE_COUNT_OFS_SIDE_SIZE EQU 4   ; signed DEFW x,y")
    L.append("BATTLE_COUNT_OFS_TYPE_SIZE EQU 8   ; side0 then reflected side1")
    L.append("BattleCountBarSprite:              ; TEXTBAR[10] x1.6 [addr24,w,h]")
    L.append(f"                DEFB #{count_bar_addr & 0xFF:02X}, #{(count_bar_addr >> 8) & 0xFF:02X}, "
             f"#{(count_bar_addr >> 16) & 0xFF:02X}, {count_bar_w}, {count_bar_h}")
    count_offset_gd = [
        "GDBattleCountOffsetTab:              ; [type][side] signed top-left x,y in FT vertex units",
        "                                        ; relative to canonical (cell centre, cell bottom-9) anchor",
    ]
    for type_index, (side_offsets, bin_offsets) in enumerate(
            zip(count_badge["offsets"], count_badge["bin_offsets"])):
        values = [round(value * 25.6) for xy in side_offsets for value in xy]
        (normal, reflected) = side_offsets
        left, right = bin_offsets
        count_offset_gd.append(
            "                DEFW " + ", ".join(map(str, values))
            + f"   ; type {type_index}: L/R BIN={left}/{right}, logical {normal}/{reflected}"
        )
    count_offset_gd.append(
        "GDBattleCountBinOffsetTab:           ; signed logical BIN offsets left,right; front-unit suppression"
    )
    for left, right in count_badge["bin_offsets"]:
        count_offset_gd.append(f"                DEFB {left}, {right}")
    LS.extend(count_offset_gd)
    L.append("Battle_Count_Begin_DL:")
    L.append("                FT_BITMAP_TRANSFORM_A 256")    # цифры 1:1 native (не апскейл фона ×1.6)
    L.append("                FT_BITMAP_TRANSFORM_E 256")
    L.append("Battle_Count_Xform_DL_SIZE EQU $ - Battle_Count_Begin_DL")
    # Inherit Battle_Units_PaletteSource. During the result fade this is the
    # faded unit palette; casualty blocks explicitly restore WinDlg's bright one.
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append("Battle_Count_Begin_DL_SIZE EQU $ - Battle_Count_Begin_DL")
    L.append("BattleCountDigitTab:                   ; smallWhite '0'-'9' ×1.6, реальные ширины [lo,mid,hi,w,h]")
    for (addr, w, h) in count_digits:
        L.append(f"                DEFB #{addr & 0xFF:02X}, #{(addr >> 8) & 0xFF:02X}, "
                 f"#{(addr >> 16) & 0xFF:02X}, {w}, {h}")
    L.append("BattleCountKSpr:                       ; smallWhite 'K' x1.6 [addr24,w,h]")
    L.append(f"                DEFB #{count_k_addr & 0xFF:02X}, #{(count_k_addr >> 8) & 0xFF:02X}, "
             f"#{(count_k_addr >> 16) & 0xFF:02X}, {count_k_w}, {count_k_h}")
    L.append("Battle_Count_End_DL:")
    L.append("                FT_END")
    L.append("Battle_Count_End_DL_SIZE EQU $ - Battle_Count_End_DL")
    # --- Потери боя (faithful drawMiniMonsters): MONS32 ×1.6 + exact non-compact offsets. ---
    # --- «None» (×1.6 бел., статус-палитра). Y линий потерь — vertex 1/16px. ---
    cas_icons, none_spr, cas_atk_vy, cas_def_vy, arrow_spr, arrow_start_ofs, target_center_y = casualties
    casualty_gd = ["GDBattleCasualtyIconTab:               ; MONS32 ×1.6 [lo,mid,hi,w,h]"]
    for (addr, w, h, _dx, _dy) in cas_icons:
        casualty_gd.append(f"                DEFB #{addr & 0xFF:02X}, #{(addr >> 8) & 0xFF:02X}, "
                           f"#{(addr >> 16) & 0xFF:02X}, {w}, {h}")
    casualty_gd.append("GDBattleCasualtyOfsTab:                ; drawMiniMonsters !isCompact dx,dy (FT vertex)")
    for (_addr, _w, _h, dx, dy) in cas_icons:
        casualty_gd.append(f"                DEFW {dx}, {dy}")
    na, nw, nh = none_spr
    L.append("BattleNoneSprite:                      ; «None» ×1.6 бел. [lo,mid,hi,w,h] (статус-палитра)")
    L.append(f"                DEFB #{na & 0xFF:02X}, #{(na >> 8) & 0xFF:02X}, "
             f"#{(na >> 16) & 0xFF:02X}, {nw}, {nh}")
    L.append(f"BATTLE_CAS_ATK_Y     EQU {cas_atk_vy}")
    L.append(f"BATTLE_CAS_DEF_Y     EQU {cas_def_vy}")
    # drawMiniMonsters(count==occupied, first==0): slots are consumed right-to-left and each
    # occupied type owns one equal chunk of the 288px line. Store the exact integer centers
    # relative to summaryRoi.x+13; the index table points to N=1/2/3/4 sub-sequences.
    _cas_centers = (144, 216, 72, 240, 144, 48, 252, 180, 108, 36)
    L.append(f"BATTLE_CAS_LINE_X    EQU {(wlx + WIN_BORDER + 13) * 256 // 10}")
    casualty_gd.append("GDBattleCasualtyCenterIndexTab:        ; byte offsets for occupied counts 1..4")
    casualty_gd.append("                DEFB 0, 2, 6, 12")
    casualty_gd.append("GDBattleCasualtyCenterTab:             ; exact equal-column centers, right-to-left (FT vertex)")
    casualty_gd.append("                DEFW " + ", ".join(str(v * 256 // 10) for v in _cas_centers))
    LS.extend(casualty_gd)
    arrow_gd = ["GDBattleArrowSrcTab:                   ; ARCH_MSL[angle*2+side] ×1.6 [lo,mid,hi,w,h]"]
    for (addr, w, h, _ox, _oy, _hw, _hh) in arrow_spr:
        arrow_gd.append(f"                DEFB #{addr & 0xFF:02X}, #{(addr >> 8) & 0xFF:02X}, "
                        f"#{(addr >> 16) & 0xFF:02X}, {w}, {h}")
    arrow_gd.append("GDBattleArrowRenderOfsTab:             ; [angle*2+side] → missileOffset vertex X,Y")
    for (_addr, _w, _h, ox, oy, _hw, _hh) in arrow_spr:
        arrow_gd.append(f"                DEFW {ox}, {oy}")
    arrow_gd.append("GDBattleArrowHalfTab:                  ; original ICN trunc(w/2),trunc(h/2) in vertex units")
    for (_addr, _w, _h, _ox, _oy, hw, hh) in arrow_spr:
        arrow_gd.append(f"                DEFW {hw}, {hh}")
    LS.extend(arrow_gd)
    L.append("BattleArcherMissileOfsTab:             ; corrected OpenHMM2 TOP/FRONT/BOTTOM path starts")
    for ox, oy in arrow_start_ofs:
        L.append(f"                DEFW {round(ox * 25.6)}, {round(oy * 25.6)}")
    L.append("BattleTargetCenterYTab:                ; STATIC Unit::GetCenterPoint Y relative to foot anchor")
    L.append("                DEFW " + ", ".join(map(str, target_center_y)))
    # --- ГЕКС-СОСЕДСТВО (fheroes2 battle_board.cpp GetIndexDirection/isValidDirection, 11×9):
    #     6 соседей на клетку {TL,TR,L,R,BL,BR} или #FF. Для гейта ближнего боя (melee→только сосед). ---
    adj_lines = ["GDBattleAdjTab:                       ; 99 ячеек × 6 соседей (#FF=нет), #91"]
    Wc, Hc = WIDTH_IN_CELLS, 9
    for idx in range(Wc * Hc):
        x, y = idx % Wc, idx // Wc
        odd = y % 2
        n = []
        n.append(idx - (Wc + 1 if odd else Wc) if not (y == 0 or (x == 0 and odd)) else 0xFF)            # TL
        n.append(idx - (Wc if odd else Wc - 1) if not (y == 0 or (x == Wc - 1 and not odd)) else 0xFF)   # TR
        n.append(idx - 1 if x != 0 else 0xFF)                                                            # L
        n.append(idx + 1 if x != Wc - 1 else 0xFF)                                                       # R
        n.append(idx + (Wc - 1 if odd else Wc) if not (y == Hc - 1 or (x == 0 and odd)) else 0xFF)       # BL
        n.append(idx + (Wc if odd else Wc + 1) if not (y == Hc - 1 or (x == Wc - 1 and not odd)) else 0xFF)  # BR
        adj_lines.append("                DEFB " + ", ".join(str(v) for v in n))
    adj_lines.append("GDBattleAdjTabEnd:")
    LS.extend(adj_lines)
    (BATTLE_INC.parent / "generated_battle_speed.inc").write_text("\n".join(LS) + "\n", encoding="utf-8")
    L.append("")
    L.append(f"BATTLE_UNIT_COUNT    EQU {len(UNIT_STATE)}")
    L.append("BATTLE_UNIT_STATE_SIZE EQU 5            ; {тип, cell, side, count_lo, count_hi}")
    L.append("BattleUnitStateInit:                   ; read-only старт; Battle_Enter → BattleUnitState")
    for (t, c, s, cnt) in UNIT_STATE:
        L.append(f"                DEFB {t}, {c}, {s}")
        L.append(f"                DEFW {cnt}")
    L.append("")
    L.append(f"BATTLE_RAMG_BASE     EQU #{BATTLE_RAMG_BASE:06X}")
    L.append(f"BATTLE_PAYLOAD_BYTES EQU {pak['payload_bytes']}")
    L.append(f"BATTLE_PAYLOAD_SECTORS EQU {pak['payload_sectors']}")
    L.append(f"BATTLE_BODY_SECTOR   EQU {pak['body_start_sector']}")
    L.append('BattlePakName:       DEFB "HMM2BATL.PAK", 0')
    L.append("")
    # --- ПКМ-попап ArmyInfo (dialog_armyinfo.cpp): стримится в ОБЛАСТЬ ФИНАЛА, финал рестримится ---
    L.append("; ПКМ-попап инфо отряда (Dialog::ArmyInfo): 2 композита по типу в PAK; RAM_G-адрес =")
    L.append("; ОБЛАСТЬ ФИНАЛЬНОГО ОКНА (не живут одновременно; при конце боя финал РЕстримится).")
    aiw, aih = ai["W"], ai["H"]
    L.append(f"ARMYINFO_W           EQU {aiw}")
    L.append(f"ARMYINFO_H           EQU {aih}")
    L.append(f"ARMYINFO_BYTES       EQU {ai['bytes']}")
    L.append(f"ARMYINFO_SECTORS     EQU {ai['sectors']}")
    L.append("ArmyInfoSecTab:      DEFW " + ", ".join(str(s) for s in ai['sec'])
             + "   ; сектор попапа по типу (в PAK)")
    L.append(f"WINDLG_SEC           EQU {ai['win_sec']}      ; сектор финала внутри payload (рестрим)")
    L.append(f"WINDLG_SECTORS       EQU {ai['win_sectors']}")
    L.append(f"BATTLE_ACTION_SEC    EQU {ai['anim_sec']}      ; top/bottom attack/shoot frames")
    L.append(f"BATTLE_ACTION_SECTORS EQU {ai['anim_sectors']}")
    L.append(f"BATTLE_ACTION_BYTES  EQU {ai['anim_bytes']}")
    L.append("BATTLE_ACTION_CACHE_CODE EQU 16              ; disjoint from ArmyInfo/settings/help")
    # позиции ДИНАМИКИ (лог. коорд. внутри окна; экранный X окна = (640−W)/2, Y = (480−H)/2):
    aix, aiy = (640 - aiw) // 2, (480 - aih) // 2
    L.append(f"ARMYINFO_X           EQU {aix}      ; экранное лево окна (лог.640×480)")
    L.append(f"ARMYINFO_Y           EQU {aiy}")
    L.append("; значения статов: value @ x+406; Hit Points Left/Shots Left по типу (#FF=нет строки):")
    L.append("ArmyInfoHplYTab:     DEFB " + ", ".join(str(y) for y in ai['hpl_y'])
             + "   ; лок.Y строки Hit Points Left")
    L.append("ArmyInfoShotYTab:    DEFB " + ", ".join(str(y if y != 0xFF else 255) for y in ai['shots_y'])
             + "   ; лок.Y Shots Left (255=нет)")
    L.append("ARMYINFO_VAL_X       EQU 406    ; лок.X значений статов")
    L.append("; бокс счётчика (dialog_armyinfo.cpp:64): (80,223) 125×23, число по центру, normalWhite")
    L.append("ARMYINFO_CNT_X       EQU 80")
    L.append("ARMYINFO_CNT_Y       EQU 223")
    L.append("ARMYINFO_CNT_W       EQU 125")
    L.append("ARMYINFO_CNT_H       EQU 23")
    L.append("; точка ног монстра (x+520/4+16, y+175); спрайт из атласа юнитов, reflect по стороне")
    L.append("ARMYINFO_MON_X       EQU 146")
    L.append("ARMYINFO_MON_Y       EQU 175")
    L.append("; цифры '0'-'9' динамики: антиалиас-маски FONT ×1.6 (рисовать со status_pal, transform 256):")
    L.append("ArmyInfoDigitTab EQU BattleEvtDigitTab ; тот же normalWhite FONT ×1.6")
    dig_h = ai["digits"][0][2]
    # --- DL-фрагмент окна попапа (палитра юнитов idx0-прозр.; W×1.6=882>511 → SIZE_H;
    #     сброс SIZE_H в конце — ловушка &511-маски для следующих битмапов) ---
    sw16, sh16 = aiw * 16 // 10, aih * 16 // 10
    L.append("Battle_ArmyInfo_DL:")
    L.append("                FT_BITMAP_TRANSFORM_A 160")
    L.append("                FT_BITMAP_TRANSFORM_E 160")
    L.append("                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG")
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append("                FT_BITMAP_SOURCE BATTLE_WIN_DLG_RAMG")
    L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {aiw}, {aih}")
    L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {sw16}, {sh16}")
    L.append(f"                FT_BITMAP_SIZE_H {sw16}, {sh16}")   # макрос САМ маскирует &511 / >>9!
    L.append(f"                FT_VERTEX2F {aix * 256 // 10}, {aiy * 256 // 10}")
    L.append("Battle_ArmyInfo_DL_SIZE EQU $ - Battle_ArmyInfo_DL")
    L.append("Battle_ArmyInfo_Post_DL:              ; после окна: сброс SIZE_H (ловушка &511)")
    L.append("                FT_BITMAP_SIZE_H 0, 0")
    L.append("Battle_ArmyInfo_Post_DL_SIZE EQU $ - Battle_ArmyInfo_Post_DL")
    # --- якорь монстра попапа (точка ног (146,175) в окне): вершина = якорь + смещение кадра
    #     стойки (тот же Battle_EmitUnitVertex, что и поле) ---
    L.append("ArmyInfoMonAnchor:                    ; [type] → (ax,ay) DEFW — якорь ног монстра")
    for t in range(len(UNIT_TYPES)):
        L.append(f"                DEFW {round((aix + 146) * 25.6)}, {round((aiy + 175) * 25.6)}")
    # --- Кнопка EXIT МОДАЛЬНОГО ArmyInfo (ЛКМ по своему юниту, Dialog::BUTTONS):
    #     позиция ориг. (dialog_armyinfo.cpp:599): x = W−58−94+18 = 417, y = 221 (лок. окна).
    #     Готовые DL-фрагменты (×1.6 как окно, палитра юнитов уже в прологе окна). ---
    bx, by = aix + 417, aiy + 221
    for i, (ba, bw, bh) in enumerate(evt["ai_exit"]):
        L.append(f"Battle_AIExitBtn{i}_DL:               ; {'нажата' if i else 'отжата'}")
        L.append(f"                FT_BITMAP_SOURCE #{ba:06X}")
        L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {bw}, {bh}")
        L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {bw * 16 // 10}, {bh * 16 // 10}")
        L.append(f"                FT_VERTEX2F {bx * 256 // 10}, {by * 256 // 10}")
        L.append(f"Battle_AIExitBtn{i}_DL_SIZE EQU $ - Battle_AIExitBtn{i}_DL")
    _bw = evt["ai_exit"][0][1]
    _bh = evt["ai_exit"][0][2]
    L.append(f"AIEXIT_X0            EQU {bx}     ; hit-зона кнопки EXIT (лог. 640×480)")
    L.append(f"AIEXIT_X1            EQU {bx + _bw}")
    L.append(f"AIEXIT_Y0            EQU {by}")
    L.append(f"AIEXIT_Y1            EQU {by + _bh}")
    # --- готовые экранные константы динамики (1/16px супер-экрана 1024): ---
    #     count: центр бокса (aix+80+62, aiy+223+11), «+2» как text.draw в эталоне;
    #     значения статов: лево (aix+406, aiy+hpl_y/shots_y).
    cnt_cx16 = (aix + 80 + 62) * 256 // 10                      # центр по X (вычесть tw×8 в ASM)
    cnt_cy16 = ((aiy + 223 + 11 + 2) * 256 // 10) - dig_h * 8   # верх маски: центрY − h/2 (маска уже ×1.6)
    L.append(f"ARMYINFO_CNT_CX16    EQU {cnt_cx16}   ; центр бокса счётчика ×16 (минус tw×8)")
    L.append(f"ARMYINFO_CNT_Y16     EQU {cnt_cy16}   ; верх цифр счётчика ×16")
    L.append(f"ARMYINFO_VALX16      EQU {(aix + 406) * 256 // 10}  ; лево значений статов ×16")
    hy = [(aiy + y) * 256 // 10 for y in ai['hpl_y']]
    L.append("ArmyInfoHplY16Tab:   DEFW " + ", ".join(str(v) for v in hy)
             + "   ; Y строки Hit Points Left ×16 (по типу)")
    sy = [((aiy + y) * 256 // 10 if y != 0xFF else 0) for y in ai['shots_y']]
    L.append("ArmyInfoShotY16Tab:  DEFW " + ", ".join(str(v) for v in sy)
             + "   ; Y строки Shots Left ×16 (0=нет строки)")
    # --- ОКНО НАСТРОЕК боя (openBattleOptionDialog): стримится в ОБЛАСТЬ ФИНАЛА по кнопке
    #     Settings панели (TEXTBAR[6] @ (0,461) 49×19); финал рестримится при конце боя.
    #     Рабочий Speed: клик по зоне → speed%10+1 → Battle_ApplySpeed + динамика (иконка/строка). ---
    stw, sth = set_dyn["W"], set_dyn["H"]
    stx, sty = (BATTLE_W - stw) // 2, (BATTLE_H - sth) // 2
    sm = set_dyn["meta"]
    L.append("")
    L.append("; Окно настроек боя (стрим в область финала, как ArmyInfo)")
    L.append(f"SETTINGS_SEC         EQU {set_dyn['sec']}      ; сектор композита окна в PAK")
    L.append(f"SETTINGS_SECTORS     EQU {set_dyn['sectors']}")
    L.append(f"SETTINGS_BYTES       EQU {stw * sth}")
    L.append(f"SETTINGS_X           EQU {stx}      ; экранное лево окна (лог.640×480)")
    L.append(f"SETTINGS_Y           EQU {sty}")
    ssw16, ssh16 = stw * 16 // 10, sth * 16 // 10
    L.append("Battle_Settings_DL:")
    L.append("                FT_BITMAP_TRANSFORM_A 160")
    L.append("                FT_BITMAP_TRANSFORM_E 160")
    L.append("                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG")
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append("                FT_BITMAP_SOURCE BATTLE_WIN_DLG_RAMG")
    L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {stw}, {sth}")
    L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {ssw16}, {ssh16}")
    L.append(f"                FT_BITMAP_SIZE_H {ssw16}, {ssh16}")
    L.append(f"                FT_VERTEX2F {stx * 256 // 10}, {sty * 256 // 10}")
    L.append("Battle_Settings_DL_SIZE EQU $ - Battle_Settings_DL")
    L.append("Battle_Settings_Post_DL:              ; сброс SIZE_H (ловушка &511)")
    L.append("                FT_BITMAP_SIZE_H 0, 0")
    L.append("Battle_Settings_Post_DL_SIZE EQU $ - Battle_Settings_Post_DL")
    # динамика: иконка Speed (кадры 1/2 на bg-подложке; вбейкан кадр 0 «speed<5»)
    six, siy = stx + sm["speed_icon"][0], sty + sm["speed_icon"][1]
    for i, (ia, iw_, ih_) in enumerate(set_dyn["icons"]):
        L.append(f"Battle_SetSpdIcon{i + 1}_DL:              ; CSPANEL[{i + 1}] (speed {'≥8' if i else '5..7'})")
        L.append(f"                FT_BITMAP_SOURCE #{ia:06X}")
        L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {iw_}, {ih_}")
        L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {iw_ * 16 // 10}, {ih_ * 16 // 10}")
        L.append(f"                FT_VERTEX2F {six * 256 // 10}, {siy * 256 // 10}")
        L.append(f"Battle_SetSpdIcon{i + 1}_DL_SIZE EQU $ - Battle_SetSpdIcon{i + 1}_DL")
    # OKAY pressed (на подложке; released вбейкан)
    okx, oky, okw_, okh_ = sm["okay"]
    oa, ow_, oh_ = set_dyn["okay1"]
    L.append("Battle_SetOkay1_DL:                   ; OKAY нажата (подложка вбейкана)")
    L.append(f"                FT_BITMAP_SOURCE #{oa:06X}")
    L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {ow_}, {oh_}")
    L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {ow_ * 16 // 10}, {oh_ * 16 // 10}")
    L.append(f"                FT_VERTEX2F {(stx + okx) * 256 // 10}, {(sty + oky) * 256 // 10}")
    L.append("Battle_SetOkay1_DL_SIZE EQU $ - Battle_SetOkay1_DL")
    # строки «Speed: N» — маски ×1.6 (рисовать status-прологом: TRANSFORM 256 + STATUS_PAL);
    # вершина X = SETVAL_CX16 − w×8 (центр по иконке Speed), Y фикс.
    L.append("BattleSetValTab:                      ; [speed−1] → адрес24, w, h (маска «Speed: N» ×1.6)")
    for va, vw_, vh_ in set_dyn["vals"]:
        L.append(f"                DEFB #{va & 0xFF:02X}, #{(va >> 8) & 0xFF:02X}, #{va >> 16:02X}, {vw_}, {vh_}")
    L.append(f"SETVAL_CX16          EQU {(stx + sm['speed_val_c']) * 256 // 10}  ; центр строки значения ×16")
    L.append(f"SETVAL_Y16           EQU {(sty + sm['speed_val_y']) * 256 // 10}")
    # клик-зоны (лог. 640×480): кнопка панели, зона Speed-опции, OKAY
    L.append("BTLSET_BTN_X0        EQU 0        ; кнопка Settings панели (TEXTBAR[6] @ 0,461)")
    L.append("BTLSET_BTN_X1        EQU 49")
    L.append("BTLSET_BTN_Y0        EQU 461")
    L.append("BTLSET_BTN_Y1        EQU 480")
    L.append(f"BTLSET_SPEED_X0      EQU {six}    ; зона опции Speed (65×65)")
    L.append(f"BTLSET_SPEED_X1      EQU {six + 65}")
    L.append(f"BTLSET_SPEED_Y0      EQU {siy}")
    L.append(f"BTLSET_SPEED_Y1      EQU {siy + 65}")
    L.append(f"BTLSET_OK_X0         EQU {stx + okx}    ; зона кнопки OKAY")
    L.append(f"BTLSET_OK_X1         EQU {stx + okx + okw_}")
    L.append(f"BTLSET_OK_Y0         EQU {sty + oky}")
    L.append(f"BTLSET_OK_Y1         EQU {sty + oky + okh_}")
    # --- ПКМ-справки (showStandardTextMessage, Dialog::ZERO): 9 окон в PAK, стрим в область
    #     финала по ПКМ-hold (0..2 = кнопки Auto/Settings/Skip; 3..8 = опции окна настроек).
    L.append("")
    L.append("; ПКМ-справки: [idx] → сектор/размер в PAK; DL-фрагмент на окно (центр экрана)")
    L.append("BattleHelpSecTab:    DEFW " + ", ".join(str(hm["sec"]) for hm in set_dyn["helps"]))
    L.append("BattleHelpSecN:      DEFB " + ", ".join(str(hm["sectors"]) for hm in set_dyn["helps"]))
    L.append("Battle_HelpPre_DL:                    ; общий пролог всех окон справок")
    L.append("                FT_BITMAP_TRANSFORM_A 160")
    L.append("                FT_BITMAP_TRANSFORM_E 160")
    L.append("                FT_PALETTE_SOURCE BATTLE_UNIT_PAL_RAMG")
    L.append("                FT_BEGIN FT_BITMAPS")
    L.append("                FT_BITMAP_SOURCE BATTLE_WIN_DLG_RAMG")
    L.append("Battle_HelpPre_DL_SIZE EQU $ - Battle_HelpPre_DL")
    # Several logical help dialogs have exactly the same geometry. Their streamed
    # pixels still differ, but the four EVE commands below depend only on W/H and
    # the resulting centered vertex. Emit each geometry once and keep every
    # logical Battle_HelpN_DL name as an EQU alias for the unchanged pointer table.
    help_dl_canonical: dict[tuple[int, int, int, int], int] = {}
    help_dl_size_emitted = False
    for i, hm in enumerate(set_dyn["helps"]):
        hw, hh = hm["W"], hm["H"]
        hx, hy = (BATTLE_W - hw) // 2, (BATTLE_H - hh) // 2
        signature = (hw, hh, hx, hy)
        canonical = help_dl_canonical.get(signature)
        if canonical is not None:
            L.append(f"Battle_Help{i}_DL EQU Battle_Help{canonical}_DL  ; same geometry as window {canonical}")
            continue
        help_dl_canonical[signature] = i
        L.append(f"Battle_Help{i}_DL:                     ; LAYOUT/SIZE/VERTEX окна {i} (пролог общий)")
        L.append(f"                FT_BITMAP_LAYOUT FT_PALETTED4444, {hw}, {hh}")
        L.append(f"                FT_BITMAP_SIZE FT_NEAREST, FT_BORDER, FT_BORDER, {hw * 16 // 10}, {hh * 16 // 10}")
        L.append(f"                FT_BITMAP_SIZE_H {hw * 16 // 10}, {hh * 16 // 10}")
        L.append(f"                FT_VERTEX2F {hx * 256 // 10}, {hy * 256 // 10}")
        if not help_dl_size_emitted:
            L.append(f"BATTLE_HELP_DL_SIZE EQU $ - Battle_Help{i}_DL   ; 4 commands, shared by all geometries")
            help_dl_size_emitted = True
    assert help_dl_size_emitted, "at least one battle help dialog is required"
    L.append("BattleHelpDLTab:                      ; [idx] → DEFW ptr (размер общий)")
    for i in range(len(set_dyn["helps"])):
        L.append(f"                DEFW Battle_Help{i}_DL")
    # зоны ПКМ окна настроек: 6 прямоугольников (5 опций 65×65 + OKAY) → окна справок 3..8
    L.append("BattleSetHelpRects:                   ; 6 × DEFW X0,X1,Y0,Y1 (окна справок 3..8)")
    for ox, oy in ((20, 31), (112, 31), (204, 31), (53, 141), (171, 141)):
        zx, zy = stx + 16 + ox, sty + 16 + oy
        L.append(f"                DEFW {zx}, {zx + 65}, {zy}, {zy + 65}")
    L.append(f"                DEFW {stx + okx}, {stx + okx + okw_}, {sty + oky}, {sty + oky + okh_}")
    L.append("")
    L.append("                endif")
    BATTLE_INC.write_text("\n".join(L), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="HMM2BATL.PAK — экран боя (стрим-PAK).")
    ap.add_argument("--preview", type=Path, default=None, help="PNG-реконструкция поля для сверки")
    args = ap.parse_args()

    agg, ent = read_agg_index_with_expansion(AGG_PATH)
    palette = read_palette(agg_entry(agg, ent, "KB.PAL"))
    img = load_battle(palette)

    if args.preview:
        from PIL import Image
        im = Image.new("RGB", (BATTLE_W, BATTLE_H))
        px = im.load()
        for y in range(BATTLE_H):
            for x in range(BATTLE_W):
                px[x, y] = palette[img[y * BATTLE_W + x]]
        im.save(args.preview)
        print(f"preview: {args.preview}")
        return 0

    units = load_units(agg, ent)
    (payload, pal_addr, unit_pal_addr, fade_meta, shadow_pal_addr, hover_shadow_pal_addr, shadow_addr, contour_pal_addr,
     status_pal_addr, status_msgs, turn_msgs, win_dlg, top_addr, bot_addr, unit_addrs, evt,
     yellow_pal_addr, win_texts, count_digits, casualties, ai_digits, set_dyn, anim_stream,
     result_layout) = build_payload(palette, img, units, agg, ent)
    result_frames, result_sequences, result_starts = compose_result_banner_frames(agg, ent)
    assert len(result_frames) == 101
    assert all(len(frame) == RESULT_BANNER_BYTES for frame in result_frames)
    # --- ПКМ-попапы ArmyInfo (по типу) — отдельные entries PAK (в RAM_G НЕ живут постоянно:
    #     стримятся в ОБЛАСТЬ ФИНАЛЬНОГО ОКНА по ПКМ; финал рестримится при конце боя) ---
    ai_popups = [compose_armyinfo(agg, ent, t) for t in range(len(UNIT_TYPES))]   # по типу ростера
    aiW, aiH = ai_popups[0][1], ai_popups[0][2]
    for _buf, _w, _h, _hpl, _sh in ai_popups:
        assert (_w, _h) == (aiW, aiH), "попапы ArmyInfo разного размера"
    ai0 = ai_popups[0][0]                              # эталон размера (все одинаковы)
    assert aiW * aiH <= win_dlg[1] * win_dlg[2], \
        f"попап {aiW}x{aiH} больше области финала {win_dlg[1]}x{win_dlg[2]}"
    set_buf = set_dyn["buf"]
    assert set_dyn["W"] * set_dyn["H"] <= win_dlg[1] * win_dlg[2], \
        f"окно настроек {set_dyn['W']}x{set_dyn['H']} больше области финала"
    helps = [compose_help_window(agg, ent, t, b) for t, b in HELP_WINDOWS]
    for hb, hw, hh in helps:
        assert hw * hh <= win_dlg[1] * win_dlg[2], f"справка {hw}x{hh} больше области финала"
    summary = build_pak(
        [{"type": TYPE_RAMG_BLOB, "target": BATTLE_RAMG_BASE, "data": bytes(payload)}]
        + [{"type": TYPE_RAMG_BLOB, "target": 0, "data": anim_stream}]  # directional action cache
        + [{"type": TYPE_RAMG_BLOB, "target": 0, "data": frame} for frame in result_frames]
        + [{"type": TYPE_RAMG_BLOB, "target": 0, "data": bytes(p[0])} for p in ai_popups]  # target 0: вручную
        + [{"type": TYPE_RAMG_BLOB, "target": 0, "data": bytes(set_buf)}]  # окно настроек (в обл. финала)
        + [{"type": TYPE_RAMG_BLOB, "target": 0, "data": bytes(hb)} for hb, _, _ in helps],
        BATTLE_PAK_PATH,
    )
    body = summary["body_start_sector"]
    pay_secs = (len(payload) + SECTOR - 1) // SECTOR
    anim_secs = (len(anim_stream) + SECTOR - 1) // SECTOR
    result_frame_secs = RESULT_BANNER_STRIDE // SECTOR
    ai_secs = (len(ai0) + SECTOR - 1) // SECTOR
    anim_sec = body + pay_secs
    result_base_sec = anim_sec + anim_secs
    result_sectors = [result_base_sec + index * result_frame_secs for index in range(len(result_frames))]
    assert all(
        right - left == result_frame_secs
        for left, right in zip(result_sectors, result_sectors[1:])
    )
    for sequence in result_sequences:
        start = sequence["flat_start"]
        sequence["sectors"] = result_sectors[start:start + sequence["count"]]
    ai_base_sec = result_base_sec + len(result_frames) * result_frame_secs
    set_dyn["sec"] = ai_base_sec + len(ai_popups) * ai_secs   # после всех попапов, каждая с сектора
    set_dyn["sectors"] = (len(set_buf) + SECTOR - 1) // SECTOR
    hsec = set_dyn["sec"] + set_dyn["sectors"]
    help_meta = []
    for hb, hw, hh in helps:
        hs = (len(hb) + SECTOR - 1) // SECTOR
        help_meta.append({"sec": hsec, "sectors": hs, "W": hw, "H": hh})
        hsec += hs
    set_dyn["helps"] = help_meta
    win_off = win_dlg[0] - BATTLE_RAMG_BASE
    assert win_off % SECTOR == 0
    pak = {
        "payload_bytes": len(payload),
        "payload_sectors": pay_secs,
        "body_start_sector": body,
    }
    ai = {
        "W": aiW, "H": aiH,
        "hpl_y": tuple(p[3] for p in ai_popups), "shots_y": tuple(p[4] for p in ai_popups),
        "sec": tuple(ai_base_sec + i * ai_secs for i in range(len(ai_popups))),   # каждая с сектора
        "sectors": ai_secs,
        "bytes": len(ai0),
        "win_sec": body + win_off // SECTOR,                   # РЕстрим финала из payload-куска
        "win_sectors": (win_dlg[1] * win_dlg[2] + SECTOR - 1) // SECTOR,
        "digits": ai_digits,
        "anim_sec": anim_sec,
        "anim_sectors": anim_secs,
        "anim_bytes": len(anim_stream),
    }
    result_anim = {
        "layout": result_layout,
        "sequences": result_sequences,
        "result_starts": result_starts,
        "frame_sectors": result_sectors,
    }
    emit_inc(pal_addr, unit_pal_addr, fade_meta, shadow_pal_addr, hover_shadow_pal_addr, shadow_addr, contour_pal_addr,
             status_pal_addr, status_msgs, turn_msgs, win_dlg, top_addr, bot_addr, unit_addrs, evt,
             yellow_pal_addr, win_texts, count_digits, casualties, units, pak, ai, set_dyn,
             result_anim)
    print(f"battle pack -> {BATTLE_PAK_PATH.name}: payload={len(payload)} байт "
          f"({pak['payload_sectors']} сект), action-cache={len(anim_stream)} ({anim_secs} сект), "
          f"result={len(result_frames)}x{RESULT_BANNER_BYTES} ({result_frame_secs} сект/кадр), "
          f"попапы {len(ai_popups)}x{len(ai0)} ({ai_secs} сект), PAK={summary['total_bytes']} байт")
    print(f"  armyinfo: {aiW}x{aiH} @ область финала #{win_dlg[0]:06X} (sec {ai['win_sec']}), "
          f"popup sec {ai['sec'][0]}/{ai['sec'][1]}")
    print(f"  result: sec {result_sectors[0]}..{result_sectors[-1]} step {result_frame_secs}; "
          f"ping #{result_layout['ping'][0]:06X}/#{result_layout['ping'][1]:06X}; "
          f"persistent >= #{result_layout['persistent_base']:06X}")
    print(f"  inc: {BATTLE_INC}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
