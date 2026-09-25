#!/usr/bin/env python3
"""Production Z80 regression for Battle -> Adventure scene re-entry.

The ``unreal`` backend is the real project bridge:
Python drives the built Z80 code and TS-Config paging while Bridgetek's
BT8XXEMU executes the FT812 side.  This catches scene-edge bugs which a
battle-only routine test cannot see.
"""
from __future__ import annotations

import argparse
from typing import Any

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT
from unreal_vdac2 import HMM2UnrealVDAC2Machine


BATTLE_PAGE = 0xA8


def snapshot(emu: Any, label: str) -> None:
    names = (
        "GameMode",
        "AdvReenter",
        "HeroFireLatch",
        "CursorSpriteIndex",
        "BattleResult",
        "BattleResultInput",
        "BattleResultFadeTick",
    )
    values: list[str] = []
    saved_page3 = emu.mem.pages[3]
    for name in names:
        if name not in emu.sym:
            continue
        if name.startswith("Battle"):
            emu.cpu_write(0x0413, BATTLE_PAGE)
        values.append(f"{name}={emu.get_byte(emu.sym[name])}")
        emu.cpu_write(0x0413, saved_page3)
    print(
        f"{label}: PC=#{emu.reg.PC:04X} SP=#{emu.reg.SP:04X} "
        f"pages={','.join(f'{page:02X}' for page in emu.mem.pages)} "
        + " ".join(values),
        flush=True,
    )


def call_stage(emu: Any, label: str, symbol: str, max_steps: int) -> None:
    print(f"call {label}", flush=True)
    try:
        steps = emu.call(emu.sym[symbol], max_steps=max_steps)
    except BaseException:
        snapshot(emu, f"FAILED {label}")
        raise
    print(f"done {label}: {steps} instructions", flush=True)
    snapshot(emu, label)


def set_battle_byte(emu: Any, name: str, value: int) -> None:
    saved_page3 = emu.mem.pages[3]
    emu.cpu_write(0x0413, BATTLE_PAGE)
    emu.set_byte(emu.sym[name], value)
    emu.cpu_write(0x0413, saved_page3)


def get_battle_byte(emu: Any, name: str) -> int:
    saved_page3 = emu.mem.pages[3]
    emu.cpu_write(0x0413, BATTLE_PAGE)
    value = emu.get_byte(emu.sym[name])
    emu.cpu_write(0x0413, saved_page3)
    return value


def call_battle(emu: Any, name: str, max_steps: int = 8_000_000) -> int:
    saved_page3 = emu.mem.pages[3]
    emu.cpu_write(0x0413, BATTLE_PAGE)
    try:
        return emu.call(emu.sym[name], max_steps=max_steps)
    finally:
        emu.cpu_write(0x0413, saved_page3)


def battle_units(emu: Any) -> list[tuple[int, int, int, int]]:
    saved_page3 = emu.mem.pages[3]
    emu.cpu_write(0x0413, BATTLE_PAGE)
    try:
        base = emu.sym["BattleUnitState"]
        return [
            (
                emu.get_byte(base + index * 5),
                emu.get_byte(base + index * 5 + 1),
                emu.get_byte(base + index * 5 + 2),
                emu.get_word(base + index * 5 + 3),
            )
            for index in range(4)
        ]
    finally:
        emu.cpu_write(0x0413, saved_page3)


def finish_battle_action(emu: Any, limit: int = 512) -> int:
    for tick in range(1, limit + 1):
        call_battle(emu, "Battle_AnimBgTick", 2_000_000)
        if get_battle_byte(emu, "BattleMoveActive"):
            call_battle(emu, "Battle_MoveTick", 8_000_000)
        elif get_battle_byte(emu, "BattleAtkActive"):
            call_battle(emu, "Battle_AtkTick", 12_000_000)
        else:
            return tick - 1
    raise TimeoutError("battle action did not finish")


def move_active_to(emu: Any, cell: int) -> int:
    set_battle_byte(emu, "BattleHoverCell", cell)
    call_battle(emu, "Battle_ComputeReachable", 4_000_000)
    call_battle(emu, "Battle_MoveActive", 8_000_000)
    if not get_battle_byte(emu, "BattleMoveActive"):
        raise AssertionError(f"move to cell {cell} did not start")
    return finish_battle_action(emu)


def play_exact_defeat(emu: Any) -> None:
    expected = [(0, 22, 0, 40), (1, 33, 0, 4), (1, 32, 1, 30), (3, 43, 1, 0)]
    actual = battle_units(emu)
    print(f"battle entered: active={get_battle_byte(emu, 'BattleActiveUnit')} units={actual}", flush=True)
    if actual != expected:
        raise AssertionError(f"unexpected battle setup: {actual}")

    ticks = move_active_to(emu, 24)
    print(f"move 22->24: {ticks} ticks", flush=True)
    ai_steps = call_battle(emu, "Battle_AITurn", 20_000_000)
    ticks = finish_battle_action(emu)
    print(f"enemy shot 1: AI={ai_steps} instructions action={ticks} ticks units={battle_units(emu)}", flush=True)

    ticks = move_active_to(emu, 26)
    print(f"move 24->26: {ticks} ticks", flush=True)
    ai_steps = call_battle(emu, "Battle_AITurn", 20_000_000)
    ticks = finish_battle_action(emu)
    print(f"enemy shot 2: AI={ai_steps} instructions action={ticks} ticks units={battle_units(emu)}", flush=True)

    if get_battle_byte(emu, "BattleResult") != 2:
        raise AssertionError("exact battle did not end in defeat")

    # Exercise the real modal fade and its streamed WINLOSE animation before
    # leaving.  This is the state accumulated by the live game, and is the
    # important difference from forcing BattleResult immediately.
    emu.input.mouse_buttons = 0xFF
    emu.set_byte(emu.sym["Input_KEnter"], 0)
    for _ in range(180):
        # MainLoop never calls the overlay body directly: every battle tick
        # crosses the resident pager trampoline and restores slot 3 afterward.
        # Keep the accumulated paging/stack state identical to the live game.
        emu.call(emu.sym["Battle_Update_Tramp"], max_steps=30_000_000)
    print(
        "result modal settled: "
        f"input={get_battle_byte(emu, 'BattleResultInput')} "
        f"frame={get_battle_byte(emu, 'BattleResultAnimFrame')}",
        flush=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=("fast", "unreal"), default="unreal")
    parser.add_argument("--short-exit", action="store_true")
    args = parser.parse_args()

    emu: Any
    if args.backend == "unreal":
        emu = HMM2UnrealVDAC2Machine(ROOT)
    else:
        emu = HMM2FullZ80Emulator(ROOT)

    try:
        emu.input.mouse_x = 0
        emu.input.mouse_y = 0
        # Raw #FADF is active-low: #FF means no mouse button held.
        emu.input.mouse_buttons = 0xFF
        emu.input.kempston = 0
        call_stage(emu, "Platform_Init", "Platform_Init", 12_000_000)
        call_stage(emu, "Mouse_Init", "Input.Mouse.Initialize", 300_000)
        call_stage(emu, "Input_Init", "Input_Init", 300_000)
        call_stage(emu, "Game_Init", "Game_Init", 600_000_000)
        call_stage(emu, "Adventure_Enter", "Adventure_Enter", 600_000_000)

        emu.set_byte(emu.sym["EngagedMonIdx"], 2)
        call_stage(emu, "Battle_Enter_Tramp", "Battle_Enter_Tramp", 600_000_000)

        if args.short_exit:
            # Minimal scene-edge smoke test.
            set_battle_byte(emu, "BattleResult", 2)
            set_battle_byte(emu, "BattleResultFadeTick", 0)
            set_battle_byte(emu, "BattleResultAnimTickC", 2)
            set_battle_byte(emu, "BattleResultInput", 1)
            set_battle_byte(emu, "BattleHelpShow", 0xFF)
        else:
            play_exact_defeat(emu)
        emu.set_byte(emu.sym["Input_KEnter"], 1)
        call_stage(emu, "Battle_Update_Tramp exit", "Battle_Update_Tramp", 600_000_000)

        if emu.get_byte(emu.sym["GameMode"]) != emu.sym["GAME_MODE_ADVENTURE"]:
            raise AssertionError("battle exit did not restore Adventure mode")
        if emu.get_byte(emu.sym["AdvReenter"]) != 0:
            raise AssertionError("Adventure_Enter left AdvReenter armed")
        if emu.get_byte(emu.sym["HeroFireLatch"]) != 1:
            raise AssertionError("Adventure_Enter did not finish after battle exit")
        if emu.get_byte(emu.sym["CursorSpriteIndex"]) != 0:
            raise AssertionError("Adventure cursor was not restored after battle exit")
        # In the real MainLoop the transition returns directly into Render_Frame.
        # The scene-edge contract is not complete until that first map frame has
        # been built and submitted; this also detects DL-staging/stack collisions.
        call_stage(emu, "Render_Frame after exit", "Render_Frame", 100_000_000)
        print(f"OK: Battle -> Adventure re-entry completed on {args.backend} backend")
        return 0
    finally:
        close = getattr(emu, "close", None)
        if close is not None:
            close()


if __name__ == "__main__":
    raise SystemExit(main())
