#!/usr/bin/env python3
"""Одна видимая проверка дальнего выстрела лучника игрока в Unreal.

Скрипт входит в настоящий бой с бродячими Peasant x80, вручную перемещает
крестьян и стреляет лучником, проверяет живое состояние страницы #A8,
сохраняет кадры снаряда и результата и закрывает только запущенный им Unreal.
Автобой не включается.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bstate as B  # noqa: E402
import realflow_click as R  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
UNREAL_DIR = Path(r"C:/Users/Администратор/Desktop/unreal_x64")
UNREAL_EXE = UNREAL_DIR / "Unreal.exe"
FRAME = UNREAL_DIR / "ft812_dump.bmp"
DIAG = ROOT / "Diagnostics"
UNIT_SIZE = 5


def fail(message: str) -> None:
    raise RuntimeError(message)


def resident_snapshot() -> dict[str, object]:
    data = dump_page(0x05)
    word = lambda offset: data[offset] | (data[offset + 1] << 8)
    return {
        "mode": data[0x203],
        "tile": (data[0x213], data[0x214]),
        "pixel": (word(0x20F), word(0x211)),
        "target": (data[0x215], data[0x216]),
        "step": (data[0x220], data[0x221]),
        "path_len": data[0x223],
        "path_index": data[0x224],
        "move_points": data[0x245],
        "walk": data[0x27C],
        "engaged": data[B.SYM["EngagedMonIdx"] - 0x4000],
    }


def cell_xy(cell: int) -> tuple[int, int]:
    row, col = divmod(cell, 11)
    return 89 - (22 if row & 1 else 0) + 44 * col + 22, 62 + 42 * row + 26


def click(x: int, y: int, probe: bool = False) -> None:
    R.set_pos(x, y)
    time.sleep(0.7)
    # Держим каждое состояние несколько кадров эмулятора. Частая перезапись
    # десятибайтового файла сталкивается с fopen/fread и может потерять клик,
    # если читатель увидит частичную запись.
    R.write_vm(1, 0, 0, 0)
    time.sleep(0.2)
    R.write_vm(1, 1, 0, 0)
    time.sleep(0.3)
    if probe:
        resident = dump_page(0x05)
        input_state = resident[B.SYM["InputState"] - 0x4000]
        held = battle_snapshot()
        print(f"Archer held-click probe: InputState=#{input_state:02X}, battle={held}")
    R.write_vm(1, 0, 0, 0)
    time.sleep(0.12)


def game_mode() -> int:
    return R.read_state()[5]


def wait_game_mode(expected: int, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = R.read_state()
        if last[5] == expected:
            return
        time.sleep(0.25)
    fail(f"GameMode did not become {expected}; last input state={last}")


def dump_page(page: int) -> bytes:
    if R.STATEDUMP.exists():
        R.STATEDUMP.unlink()
    R.DUMPREQ.write_text(f"{page:02X}", encoding="ascii")
    for _ in range(60):
        time.sleep(0.05)
        if R.STATEDUMP.exists():
            return R.STATEDUMP.read_bytes()
    fail(f"no physical-page dump for #{page:02X}")


def menu_screen() -> int:
    data = dump_page(0xA7)
    return data[B.SYM["MenuScreen"] - 0xC000]


def wait_menu_screen(expected: int, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = menu_screen()
        if last == expected:
            return
        time.sleep(0.1)
    fail(f"MenuScreen did not become {expected}; last={last}")


def battle_snapshot() -> dict[str, object]:
    data = B.dump_a8()
    state = B.addr("BattleUnitState")
    units = []
    for unit in range(4):
        offset = state + unit * UNIT_SIZE
        units.append(
            {
                "type": data[offset],
                "cell": data[offset + 1],
                "side": data[offset + 2],
                "count": data[offset + 3] | (data[offset + 4] << 8),
            }
        )
    shots = B.addr("BattleUnitShots")
    return {
        "active": data[B.addr("BattleActiveUnit")],
        "units": units,
        "shots": tuple(data[shots + unit] for unit in range(4)),
        "move": data[B.addr("BattleMoveActive")],
        "attack": data[B.addr("BattleAtkActive")],
        "shoot": data[B.addr("BattleAtkShoot")],
        "arrow": data[B.addr("BattleArrowActive")],
        "hover": data[B.addr("BattleHoverCell")],
        "status": data[B.addr("BattleStatusMsg")],
        "latch": data[B.addr("BattleExitLatch")],
        "target": data[B.addr("BattleTargetUnit")],
        "melee": data[B.addr("BattleWasMelee")],
        "result": data[B.addr("BattleResult")],
    }


def wait_ready(active: int, timeout: float) -> dict[str, object]:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = battle_snapshot()
        if (
            last["active"] == active
            and last["move"] == 0
            and last["attack"] == 0
            and last["result"] == 0
        ):
            return last
        time.sleep(0.08)
    fail(f"battle did not reach idle active idx{active}; last={last}")


def save_frame(name: str) -> Path:
    output = DIAG / name
    Image.open(FRAME).convert("RGB").save(output)
    return output


def main() -> None:
    subprocess.run(
        [sys.executable, str(ROOT / "Source/Tools/sync_unreal_build.py"), "--check-only"],
        cwd=ROOT,
        check=True,
    )
    proc = subprocess.Popen([str(UNREAL_EXE), "hmm2_vdac2.spg"], cwd=UNREAL_DIR)
    try:
        time.sleep(13)
        print(f"menu input state before New Game: {R.read_state()}")
        click(522, 232)  # New Game -> submenu
        wait_menu_screen(1, 10)
        click(523, 77)   # Standard -> scenario
        wait_menu_screen(2, 15)
        click(188, 418)  # OKAY -> Adventure
        wait_game_mode(0, 20)

        # На текущей карте SKIRMISH (20,13) — MapMonsterTab Peasant x80.
        x, y = R.find_tile_pixel(20, 13)
        click(x, y)  # первый клик выбирает цель и строит маршрут
        time.sleep(1.5)
        click(x, y)  # второй клик запускает движение, как в оригинальной HMM2
        wait_game_mode(2, 45)

        approach = resident_snapshot()
        if (
            approach["tile"] != (21, 14)
            or approach["pixel"] != (672, 448)
            or approach["walk"] != 0
            or approach["engaged"] != 3
        ):
            fail(f"left battle started before completed stay-front position: {approach}")

        initial = wait_ready(0, 10)
        B.assert_battle_code_unchanged("начало боя с левым монстром")
        units = initial["units"]
        if units[1]["type"] != 1 or units[1]["count"] == 0:
            fail(f"player Archer stack is absent: {initial}")
        if units[2]["type"] != 0 or units[2]["count"] != 80:
            fail(f"wrong live proof encounter (expected Peasant x80): {initial}")

        # Крестьяне игрока проходят две доступные клетки и завершают ход;
        # затем действует ИИ врага, оставляя активным лучника игрока idx1.
        click(*cell_xy(24))
        archer_turn = wait_ready(1, 20)
        B.assert_battle_code_unchanged("ход лучника против левого монстра")
        target_cell = archer_turn["units"][2]["cell"]
        target_before = archer_turn["units"][2]["count"]
        shots_before = archer_turn["shots"][1]
        if shots_before == 0:
            fail(f"player Archer has no ammunition before its turn: {archer_turn}")

        R.set_pos(*cell_xy(target_cell))
        time.sleep(0.8)
        aimed = battle_snapshot()
        print(f"Archer aim before click: {aimed}")
        if aimed["hover"] != target_cell:
            fail(f"battle hover missed target cell {target_cell}: {aimed}")
        click(*cell_xy(target_cell), probe=True)
        saw_shoot = False
        saw_arrow = False
        arrow_frame = None
        deadline = time.monotonic() + 8
        last = None
        while time.monotonic() < deadline:
            last = battle_snapshot()
            saw_shoot |= last["shoot"] == 1
            if last["arrow"]:
                saw_arrow = True
                if arrow_frame is None:
                    arrow_frame = save_frame("archer_shot_projectile.png")
            if saw_shoot and last["attack"] == 0:
                break
            time.sleep(0.03)
        else:
            fail(f"Archer ranged action did not finish; last={last}")

        final = battle_snapshot()
        B.assert_battle_code_unchanged("после выстрела по левому монстру")
        shots_after = final["shots"][1]
        target_after = final["units"][2]["count"]
        final_frame = save_frame("archer_shot_after.png")
        if not saw_shoot:
            fail(f"live action was not classified as a shot: {final}")
        if not saw_arrow:
            fail(f"live shot never activated the projectile: {final}")
        if shots_after != shots_before - 1:
            fail(f"live shot count mismatch: {shots_before}->{shots_after}")
        if target_after >= target_before:
            fail(f"live shot caused no casualties: {target_before}->{target_after}")

        print(
            "OK: visible left Peasant x80 encounter and Archer shot; "
            f"approach={approach}, "
            f"shots {shots_before}->{shots_after}, "
            f"enemy Peasants {target_before}->{target_after}, "
            f"projectile={arrow_frame}, after={final_frame}"
        )
    finally:
        R.release_pos()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


if __name__ == "__main__":
    main()
