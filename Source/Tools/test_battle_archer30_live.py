#!/usr/bin/env python3
"""Одна видимая проверка Unreal: подход и точный бой с Archer x30."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bstate as B  # noqa: E402
import realflow_click as R  # noqa: E402
import test_battle_shoot_live as live  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
UNREAL_DIR = Path(r"C:/Users/Администратор/Desktop/unreal_x64")
UNREAL_EXE = UNREAL_DIR / "Unreal.exe"
FRAME = UNREAL_DIR / "ft812_dump.bmp"
DIAG = ROOT / "Diagnostics"
UNIT_SIZE = 5


def fail(message: str) -> None:
    raise RuntimeError(message)


def resident_snapshot() -> dict[str, object]:
    data = live.dump_page(0x05)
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
        # EngagedMonIdx находится по #7006 в текущем резидентном образе page6.
        "engaged": data[B.SYM["EngagedMonIdx"] - 0x4000],
    }


def wait_battle_state(predicate, timeout: float, description: str) -> dict[str, object]:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = live.battle_snapshot()
        if predicate(last):
            return last
        time.sleep(0.06)
    fail(f"{description}; last={last}")


def verify_live_code(stage: str) -> None:
    B.assert_battle_code_unchanged(stage)


def main() -> None:
    subprocess.run(
        [sys.executable, str(ROOT / "Source/Tools/sync_unreal_build.py"), "--check-only"],
        cwd=ROOT,
        check=True,
    )
    proc = subprocess.Popen([str(UNREAL_EXE), "hmm2_vdac2.spg"], cwd=UNREAL_DIR)
    try:
        time.sleep(13)
        live.click(522, 232)
        live.wait_menu_screen(1, 10)
        live.click(523, 77)
        live.wait_menu_screen(2, 15)
        live.click(188, 418)
        live.wait_game_mode(0, 20)

        x, y = R.find_tile_pixel(27, 10)
        live.click(x, y)
        time.sleep(1.5)
        live.click(x, y)
        live.wait_game_mode(2, 45)

        approach = resident_snapshot()
        if (
            approach["tile"] != (27, 11)
            or approach["pixel"] != (864, 352)
            or approach["walk"] != 0
            or approach["engaged"] != 2
        ):
            fail(f"battle started before the completed stay-front position: {approach}")

        initial = live.wait_ready(0, 12)
        verify_live_code("initial battlefield")
        units = initial["units"]
        if (
            units[0]["type"],
            units[0]["cell"],
            units[0]["count"],
            units[1]["type"],
            units[1]["cell"],
            units[1]["count"],
            units[2]["type"],
            units[2]["cell"],
            units[2]["count"],
        ) != (0, 22, 40, 1, 33, 4, 1, 32, 30):
            fail(f"wrong exact battle state: {initial}")

        live.click(*live.cell_xy(24))
        after_first = wait_battle_state(
            lambda state: (
                state["result"] == 0
                and state["active"] == 0
                and state["move"] == 0
                and state["attack"] == 0
                and state["units"][0]["cell"] == 24
                and state["units"][1]["count"] == 0
            ),
            25,
            "first enemy Archer action did not complete",
        )
        verify_live_code("after first enemy shot")

        live.click(*live.cell_xy(26))
        defeat = wait_battle_state(
            lambda state: (
                state["result"] == 2
                and state["move"] == 0
                and state["attack"] == 0
                and state["units"][0]["count"] == 0
            ),
            25,
            "exact battle did not reach Defeat",
        )
        verify_live_code("after second enemy shot")
        time.sleep(1.2)
        frame_path = DIAG / "archer30_defeat_live.png"
        Image.open(FRAME).convert("RGB").save(frame_path)
        verify_live_code("settled Defeat frame")

        print(
            "OK: visible exact Archer x30 battle; "
            f"approach={approach}, after_first={after_first['units']}, "
            f"defeat={defeat['units']}, frame={frame_path}"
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
