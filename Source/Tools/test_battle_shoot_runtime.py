#!/usr/bin/env python3
"""Deterministic Z80 regression for one complete ranged battle action.

This maps the built battle overlay and executes its production routines directly.
It deliberately avoids Unreal boot/input so a broken SHOOT -> projectile -> damage
state machine fails quickly and reproducibly.
"""
from __future__ import annotations

import re

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT


BATTLE_PAGE = 0xA8
UNIT_COUNT = 4
UNIT_SIZE = 5


def fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def verify_animation_lookup(emu: HMM2FullZ80Emulator) -> None:
    """Resolve every generated sequence entry through production Z80 code."""
    generated = (ROOT / "Source/ASM/generated_battle_speed.inc").read_text(encoding="utf-8")
    pattern = re.compile(
        r"(?m)^GDBattleSeq(\d+)_([A-Z0-9_]+):\s+DEFB\s+([^;\r\n]+)"
    )
    checked = 0
    for match in pattern.finditer(generated):
        unit_type = int(match.group(1))
        group = match.group(2)
        values = [int(value.strip(), 0) for value in match.group(3).split(",")]
        length, slots = values[0], values[1:]
        if length != len(slots):
            fail(f"generated sequence {unit_type}:{group} has a bad length")
        symbol = f"BATTLE_GRP_{group}"
        if symbol not in emu.sym:
            fail(f"generated sequence {unit_type}:{group} has no group symbol")
        for frame_index, expected_slot in enumerate(slots):
            emu.set_byte(emu.sym["BattleTmpType"], unit_type)
            emu.call(
                emu.sym["Battle_SeqSlot"],
                c=emu.sym[symbol],
                e=frame_index,
                max_steps=1_000_000,
            )
            actual_slot = emu.get_byte(emu.sym["BattleAnimSlot"])
            if actual_slot != expected_slot:
                fail(
                    f"animation lookup mismatch {unit_type}:{group}[{frame_index}]: "
                    f"expected slot {expected_slot}, got {actual_slot}"
                )
            checked += 1
    if checked == 0:
        fail("no generated animation sequences were checked")
    print(f"OK: production Z80 resolved all {checked} generated animation frames")


def main() -> None:
    emu = HMM2FullZ80Emulator(ROOT)
    emu.call(emu.sym["Platform_Init"], max_steps=12_000_000)
    if not emu.fmaddr_enabled:
        fail("FMADDR is not enabled after Platform_Init")
    emu.cpu_write(0x0413, BATTLE_PAGE)
    verify_animation_lookup(emu)

    state = emu.sym["BattleUnitState"]
    initial = emu.sym["BattleUnitStateInit"]
    for offset in range(UNIT_COUNT * UNIT_SIZE):
        emu.set_byte(state + offset, emu.get_byte(initial + offset))
    for name in ("BattleActed", "BattleRetaliated"):
        base = emu.sym[name]
        for unit in range(UNIT_COUNT):
            emu.set_byte(base + unit, 0)

    # Archer idx1 and Dwarf idx3 are placed remotely on one row.  FRONT shoot
    # stays resident and does not need an SD-streamed top/bottom action cache.
    archer = 1
    target = 3
    emu.set_byte(state + archer * UNIT_SIZE + 1, 33)
    emu.set_byte(state + target * UNIT_SIZE + 1, 37)
    emu.call(emu.sym["Battle_InitHP"], max_steps=2_000_000)
    emu.call(emu.sym["Battle_InitShots"], max_steps=2_000_000)
    emu.set_byte(emu.sym["BattleActiveUnit"], archer)
    emu.set_byte(emu.sym["BattleTargetUnit"], target)

    shots_addr = emu.sym["BattleUnitShots"] + archer
    hp_addr = emu.sym["BattleUnitHP"] + target * 2
    shots_before = emu.get_byte(shots_addr)
    hp_before = emu.get_word(hp_addr)
    if shots_before == 0:
        fail("Archer was initialized without shots")

    emu.call(emu.sym["Battle_AttackAllowed"], max_steps=1_000_000)
    if emu.reg.A == 0 or emu.get_byte(emu.sym["BattleWasMelee"]) != 0:
        fail("remote Archer attack was not classified as ranged")
    emu.call(emu.sym["Battle_StartAttack"], max_steps=4_000_000)

    if emu.get_byte(emu.sym["BattleAtkActive"]) == 0:
        fail("ranged action did not start")
    if emu.get_byte(emu.sym["BattleAtkShoot"]) != 1:
        fail("ranged action lost BattleAtkShoot")
    if emu.get_byte(shots_addr) != shots_before - 1:
        fail("ranged action did not consume exactly one shot")

    saw_arrow = False
    saw_damage_after_arrow = False
    for _tick in range(512):
        emu.call(emu.sym["Battle_AnimBgTick"], max_steps=2_000_000)
        if emu.get_byte(emu.sym["BattleAtkActive"]):
            emu.call(emu.sym["Battle_AtkTick"], max_steps=4_000_000)
        arrow_active = emu.get_byte(emu.sym["BattleArrowActive"])
        hp_now = emu.get_word(hp_addr)
        if arrow_active:
            saw_arrow = True
            if hp_now != hp_before:
                fail("target took ranged damage before the projectile landed")
        elif saw_arrow and hp_now < hp_before:
            saw_damage_after_arrow = True
        if emu.get_byte(emu.sym["BattleAtkActive"]) == 0 and saw_damage_after_arrow:
            break
    else:
        fail("ranged action did not finish within 512 battle ticks")

    if not saw_arrow:
        fail("ranged action never activated the projectile")
    if not saw_damage_after_arrow:
        fail("ranged action finished without post-projectile damage")
    if emu.get_byte(shots_addr) != shots_before - 1:
        fail("shot count changed more than once during the ranged action")

    print(
        "OK: Z80 ranged action completed; "
        f"shots {shots_before}->{emu.get_byte(shots_addr)}, "
        f"target HP {hp_before}->{emu.get_word(hp_addr)}"
    )

    # Reproduce the complete live click path seen in Unreal: Archer idx1 at 33
    # aims at the remote Peasant idx2 at 42.  Hover/status are valid before the
    # press, so Battle_Update itself must enter the same ranged action.
    for offset in range(UNIT_COUNT * UNIT_SIZE):
        emu.set_byte(state + offset, emu.get_byte(initial + offset))
    emu.set_byte(state + 0 * UNIT_SIZE + 1, 24)
    emu.set_byte(state + 1 * UNIT_SIZE + 1, 33)
    emu.set_byte(state + 2 * UNIT_SIZE + 0, 0)
    emu.set_byte(state + 2 * UNIT_SIZE + 1, 42)
    emu.set_word(state + 2 * UNIT_SIZE + 3, 80)
    emu.set_word(state + 3 * UNIT_SIZE + 3, 0)
    emu.call(emu.sym["Battle_InitHP"], max_steps=2_000_000)
    emu.call(emu.sym["Battle_InitShots"], max_steps=2_000_000)
    emu.call(emu.sym["Battle_InitIdle"], max_steps=2_000_000)
    emu.set_byte(emu.sym["BattleActiveUnit"], 1)
    emu.set_byte(emu.sym["BattleResult"], 0)
    emu.set_byte(emu.sym["BattleAutoMode"], 0)
    emu.set_byte(emu.sym["BattleMoveActive"], 0)
    emu.set_byte(emu.sym["BattleAtkActive"], 0)
    emu.set_byte(emu.sym["BattleExitLatch"], 0)
    emu.set_byte(emu.sym["ArmyInfoShow"], 0)
    emu.set_byte(emu.sym["BattleSettingsOpen"], 0)
    emu.set_byte(emu.sym["BattleHelpShow"], 0xFF)
    emu.set_word(emu.sym["Input.Mouse.PositionX"], 485)
    emu.set_word(emu.sym["Input.Mouse.PositionY"], 214)
    # The fast harness exposes the raw #FADF byte: idle=#FF, LMB press=#FE.
    emu.input.mouse_buttons = 0xFF
    emu.call(emu.sym["Battle_Update"], max_steps=8_000_000)
    if emu.get_byte(emu.sym["BattleHoverCell"]) != 42:
        fail("full click regression did not hover live target cell 42")
    if emu.get_byte(emu.sym["BattleStatusMsg"]) != 9:
        fail("full click regression did not expose Shoot Peasant status")
    emu.input.mouse_buttons = 0xFE
    emu.call(emu.sym["Battle_Update"], max_steps=8_000_000)
    if emu.get_byte(emu.sym["BattleAtkActive"]) == 0:
        emu.set_byte(emu.sym["BattleExitLatch"], 0)
        watched_names = (
            "Battle_Update.fieldpress",
            "Battle_AttackAllowed",
            "Battle_Update.directattack",
            "Battle_Update.sword",
            "Battle_StartAttack",
            "Battle_Update.cantret",
            "Battle_Update.ownunit",
            "Battle_Update.moveact",
        )
        watched = {emu.sym[name]: name for name in watched_names}
        events = []
        emu.reg.SP = (emu.reg.SP - 2) & 0xFFFF
        emu.set_word(emu.reg.SP, 0xFFFE)
        emu.reg.PC = emu.sym["Battle_Update.fieldpress"]
        for _ in range(2_000_000):
            if emu.reg.PC == 0xFFFE:
                break
            if emu.reg.PC in watched:
                events.append(
                    f"{watched[emu.reg.PC]} "
                    f"A={emu.reg.A:02X} BC={emu.reg.BC:04X} "
                    f"DE={emu.reg.DE:04X} HL={emu.reg.HL:04X}"
                )
            emu.step()
        else:
            events.append("trace timeout")
        fail(
            "full Battle_Update click accepted the latch but did not start ranged action; "
            f"latch={emu.get_byte(emu.sym['BattleExitLatch'])} "
            f"shots={emu.get_byte(emu.sym['BattleUnitShots'] + 1)}; "
            f"path={' | '.join(events)}"
        )
    if emu.get_byte(emu.sym["BattleAtkShoot"]) != 1:
        fail("full Battle_Update click started a non-ranged action")
    if emu.get_byte(emu.sym["BattleUnitShots"] + 1) != 11:
        fail("full Battle_Update click did not consume exactly one Archer shot")
    print("OK: full Z80 Battle_Update click starts Archer ranged action")


if __name__ == "__main__":
    main()
