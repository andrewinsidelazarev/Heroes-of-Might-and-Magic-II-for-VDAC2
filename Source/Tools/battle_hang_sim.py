#!/usr/bin/env python3
"""Finite-state checker for battle hangs found in production Z80 code.

This is deliberately not a Z80 emulator and does not replace a visible Unreal
proof run.  It models the small, finite control-flow/state space of known battle
hangs so a captured state can be checked exhaustively and kept as a regression.

The first saved case is the blocked-archer hang in Battle_AIArcMeleePick:

* enemy archer: unit idx2, cell 32;
* player Peasants: idx0, initial cell 22;
* player Archers: idx1, initial cell 33;
* old code stored BattleArcEIdx only for a set adjacency bit;
* fixed code stores the candidate index on every loop iteration.

Run from the project root:

    python Source/Tools/battle_hang_sim.py

Exit code 0 means that the fixed selector terminates for the complete mask and
board-placement supersets.  Assertions also preserve the exact old #01 repro.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


BOARD_WIDTH = 11
BOARD_HEIGHT = 9
BOARD_CELLS = BOARD_WIDTH * BOARD_HEIGHT
DEFAULT_UNIT_COUNT = 4


def adjacent_cells(cell: int) -> tuple[int, ...]:
    """Match battle_pack.py BattleAdjTab ({TL, TR, L, R, BL, BR})."""

    if not 0 <= cell < BOARD_CELLS:
        raise ValueError(f"cell must be in 0..{BOARD_CELLS - 1}: {cell}")
    x, y = cell % BOARD_WIDTH, cell // BOARD_WIDTH
    odd = y & 1
    raw = (
        cell - (BOARD_WIDTH + 1 if odd else BOARD_WIDTH)
        if not (y == 0 or (x == 0 and odd))
        else None,
        cell - (BOARD_WIDTH if odd else BOARD_WIDTH - 1)
        if not (y == 0 or (x == BOARD_WIDTH - 1 and not odd))
        else None,
        cell - 1 if x != 0 else None,
        cell + 1 if x != BOARD_WIDTH - 1 else None,
        cell + (BOARD_WIDTH - 1 if odd else BOARD_WIDTH)
        if not (y == BOARD_HEIGHT - 1 or (x == 0 and odd))
        else None,
        cell + (BOARD_WIDTH if odd else BOARD_WIDTH + 1)
        if not (y == BOARD_HEIGHT - 1 or (x == BOARD_WIDTH - 1 and not odd))
        else None,
    )
    return tuple(value for value in raw if value is not None)


@dataclass(frozen=True)
class SelectorResult:
    status: str
    iterations: int
    trace: tuple[tuple[int, int], ...]


def run_arc_melee_selector(
    mask: int,
    *,
    fixed: bool,
    unit_count: int = DEFAULT_UNIT_COUNT,
    initial_enemy_index: int | None = None,
) -> SelectorResult:
    """Model the loop-control instructions of Battle_AIArcMeleePick.

    ``initial_enemy_index == unit_count - 1`` is the real entry state produced
    by Battle_AIArcThreatMaskAt/Battle_AIArcMarkDanger in this implementation.
    Damage scoring is finite for valid monster data and is irrelevant to the
    stale-index cycle, so it is intentionally outside this control-flow model.
    """

    if not 1 <= unit_count <= 8:
        raise ValueError("the adjacency mask supports 1..8 units")
    if not 0 <= mask < (1 << unit_count):
        raise ValueError(f"mask does not fit {unit_count} bits: {mask:#x}")
    enemy_index = unit_count - 1 if initial_enemy_index is None else initial_enemy_index
    candidate = 0
    seen: set[tuple[int, int]] = set()
    trace: list[tuple[int, int]] = []

    # There are only unit_count * unit_count possible (candidate, scratch)
    # pairs.  Repeating one proves a cycle; no arbitrary timeout is involved.
    while candidate < unit_count:
        state = candidate, enemy_index
        if state in seen:
            return SelectorResult("HANG", len(trace), tuple(trace))
        seen.add(state)
        trace.append(state)

        if fixed:
            # Current ASM: LD A,C / LD (BattleArcEIdx),A before the bit test.
            enemy_index = candidate
        if mask & (1 << candidate):
            # Old ASM performed the same store only on a set bit.
            enemy_index = candidate

        # .mpNext always reloads C from BattleArcEIdx and increments it.
        candidate = enemy_index + 1

    return SelectorResult("OK", len(trace), tuple(trace))


def placement_mask(
    peasant_cell: int, archer_cell: int, enemy_cell: int
) -> int:
    adjacent = set(adjacent_cells(enemy_cell))
    return (1 if peasant_cell in adjacent else 0) | (
        2 if archer_cell in adjacent else 0
    )


def enumerate_two_stack_placements(enemy_cell: int) -> Counter[int]:
    """All ordered, collision-free positions of the two live player stacks."""

    counts: Counter[int] = Counter()
    for peasant_cell in range(BOARD_CELLS):
        if peasant_cell == enemy_cell:
            continue
        for archer_cell in range(BOARD_CELLS):
            if archer_cell in (enemy_cell, peasant_cell):
                continue
            counts[placement_mask(peasant_cell, archer_cell, enemy_cell)] += 1
    return counts


def verify_asm_invariant(asm_path: Path) -> None:
    """Fail if the source-level store drifts behind the adjacency-mask test."""

    text = asm_path.read_text(encoding="utf-8")
    start = text.index("Battle_AIArcMeleePick:")
    end = text.index("Battle_AIArcherTurn:", start)
    body = text[start:end]
    loop = body.index(".mpLoop:")
    save = body.index("LD   (BattleArcEIdx), A", loop)
    mask_read = body.index("LD   A, (BattleArcAdjMask)", loop)
    if save > mask_read:
        raise AssertionError(
            "BattleArcEIdx is saved after the mask test; sparse masks can hang"
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Exhaust the saved blocked-archer battle-hang state space."
    )
    parser.add_argument("--enemy-cell", type=int, default=32)
    parser.add_argument("--peasant-cell", type=int, default=22)
    parser.add_argument("--archer-cell", type=int, default=33)
    parser.add_argument(
        "--path",
        type=int,
        nargs="+",
        default=[22, 24, 26, 28, 30, 31],
        help="Peasant cells in the saved manual repro",
    )
    parser.add_argument(
        "--asm",
        type=Path,
        default=Path("Source/ASM/battle.asm"),
        help="production source whose loop invariant must be present",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    verify_asm_invariant(args.asm)
    adjacent = sorted(adjacent_cells(args.enemy_cell))
    print(f"enemy cell={args.enemy_cell}, adjacent={adjacent}")

    print("\nALL 4-BIT MASKS (old/fixed):")
    fixed_hang_masks: list[int] = []
    for mask in range(1 << DEFAULT_UNIT_COUNT):
        if mask == 0:
            old_status = fixed_status = "NO_CALL"
        else:
            old_status = run_arc_melee_selector(mask, fixed=False).status
            fixed_status = run_arc_melee_selector(mask, fixed=True).status
            if fixed_status == "HANG":
                fixed_hang_masks.append(mask)
        print(
            f"  {mask:02X} {mask:04b}: old={old_status:7s} "
            f"fixed={fixed_status}"
        )

    counts = enumerate_two_stack_placements(args.enemy_cell)
    old_hangs: Counter[int] = Counter()
    fixed_hangs: Counter[int] = Counter()
    for mask, count in counts.items():
        if mask and run_arc_melee_selector(mask, fixed=False).status == "HANG":
            old_hangs[mask] = count
        if mask and run_arc_melee_selector(mask, fixed=True).status == "HANG":
            fixed_hangs[mask] = count

    print("\nALL LEGAL TWO-STACK PLACEMENTS:")
    for mask in range(4):
        print(
            f"  mask {mask:02X}: placements={counts[mask]:4d}, "
            f"old_hang={old_hangs[mask]:3d}, fixed_hang={fixed_hangs[mask]:3d}"
        )
    total = sum(counts.values())
    old_total = sum(old_hangs.values())
    fixed_total = sum(fixed_hangs.values())
    print(
        f"  TOTAL={total}, OLD_HANG={old_total} ({old_total / total:.6%}), "
        f"FIXED_HANG={fixed_total}"
    )

    print("\nSAVED MANUAL PATH:")
    for turn, peasant_cell in enumerate(args.path):
        mask = placement_mask(peasant_cell, args.archer_cell, args.enemy_cell)
        old_status = (
            run_arc_melee_selector(mask, fixed=False).status if mask else "NO_CALL"
        )
        fixed_status = (
            run_arc_melee_selector(mask, fixed=True).status if mask else "NO_CALL"
        )
        print(
            f"  peasant turn {turn}: cell={peasant_cell:2d}, mask={mask:02X}, "
            f"old={old_status}, fixed={fixed_status}"
        )

    # Permanent regression properties for the captured battle.
    assert sum(counts.values()) == (BOARD_CELLS - 1) * (BOARD_CELLS - 2)
    assert placement_mask(31, args.archer_cell, args.enemy_cell) == 0x01
    assert run_arc_melee_selector(0x01, fixed=False).status == "HANG"
    assert run_arc_melee_selector(0x01, fixed=True).status == "OK"
    assert not fixed_hang_masks
    assert fixed_total == 0
    print("\nOK: fixed selector terminates for the complete saved state-space superset")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
