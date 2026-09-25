#!/usr/bin/env python3
"""Execution bridge between the OpenHMM2 proof and production Z80 battle code.

There are no expected outcomes or reimplemented battle rules here. The tool
seeds Z80 from the proof's initial snapshot, observes production state changes,
and reports the first difference. In fast functional mode only render-asset
streaming is replaced with RET in the emulator's private memory copy.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT
from phys_ft812_sim import PhysFT812Machine


BATTLE_PAGE = 0xA8
UNIT_SIZE = 5
TARGET_UNIT_LIMIT = 4
BOARD_CELLS = 99

COMMAND_MOVE = 0
COMMAND_ATTACK = 1
COMMAND_SKIP = 8
TR_RETALIATED = 0x00000001
TR_MOVED = 0x00000002


class BridgeError(RuntimeError):
    pass


@dataclass(frozen=True)
class RandomDraw:
    kind: str
    lower: int
    upper: int
    value: int


@dataclass(frozen=True)
class ReferenceInput:
    header: dict[str, Any]
    units: tuple[dict[str, Any], ...]
    random_by_sequence: dict[int, tuple[RandomDraw, ...]]


class TrackingMachine(HMM2FullZ80Emulator):
    """Production machine with observation-only stack low-water tracking."""

    def __init__(self, root: Path = ROOT) -> None:
        super().__init__(root)
        self.stack_low_water = int(self.reg.SP)
        self.rng_mode = "native"
        self.rng_sequence = 0
        self.rng_tape: tuple[RandomDraw, ...] = ()
        self.rng_cursor = 0
        self.rng_used: list[RandomDraw] = []
        self.capture_recent_pcs = False
        self.recent_pcs: deque[int] = deque(maxlen=32)
        self.main_stack_top = int(self.sym.get("StackTop", self.reg.SP))
        self.main_stack_bottom = int(
            self.sym.get(
                "MainStackBottom",
                0x8000 if self.main_stack_top >= 0x8000 else 0x4700,
            )
        )
        self.loader_stack_top = int(self.sym.get("LdStackTop", 0x4300))
        self.cmd_buffer_base = int(self.sym.get("RUNTIME_DL_BUFFER", 0xB000))
        self.cmd_buffer_limit = self.cmd_buffer_base + 0x1000
        self.reset_resource_metrics()

    def reset_resource_metrics(self) -> None:
        """Begin an observation window without changing target state."""
        self.main_stack_low_water = self.main_stack_top
        self.loader_stack_low_water = self.loader_stack_top
        self.cmd_buffer_high_water = self.cmd_buffer_base
        self._sample_resource_metrics()

    def _sample_resource_metrics(self) -> None:
        sp = int(self.reg.SP)
        if self.main_stack_bottom <= sp <= self.main_stack_top:
            self.main_stack_low_water = min(self.main_stack_low_water, sp)
        if 0x4000 <= sp <= self.loader_stack_top:
            self.loader_stack_low_water = min(self.loader_stack_low_water, sp)

        ptr_symbol = self.sym.get("FT.Coprocessor.BufferPtr")
        if ptr_symbol is not None:
            ptr = self.get_word(int(ptr_symbol))
            if self.cmd_buffer_base <= ptr <= self.cmd_buffer_limit:
                self.cmd_buffer_high_water = max(self.cmd_buffer_high_water, ptr)

    def resource_metrics(self, stage: str) -> dict[str, Any]:
        same_address_window = (
            self.cmd_buffer_base <= self.main_stack_top
            and self.cmd_buffer_limit > self.main_stack_bottom
        )
        return {
            "stage": stage,
            "main_stack_top": self.main_stack_top,
            "main_stack_bottom": self.main_stack_bottom,
            "main_stack_low_water": self.main_stack_low_water,
            "main_stack_used": self.main_stack_top - self.main_stack_low_water,
            "loader_stack_top": self.loader_stack_top,
            "loader_stack_low_water": self.loader_stack_low_water,
            "cmd_buffer_base": self.cmd_buffer_base,
            "cmd_buffer_high_water": self.cmd_buffer_high_water,
            "cmd_buffer_used": self.cmd_buffer_high_water - self.cmd_buffer_base,
            "cmd_stack_margin": (
                self.main_stack_low_water - self.cmd_buffer_high_water
                if same_address_window
                else None
            ),
        }

    def begin_action_rng(
        self, mode: str, sequence: int, draws: tuple[RandomDraw, ...]
    ) -> None:
        self.rng_mode = mode
        self.rng_sequence = sequence
        self.rng_tape = tuple(draw for draw in draws if draw.kind == "damage")
        self.rng_cursor = 0
        self.rng_used = []

    def end_action_rng(self) -> tuple[RandomDraw, ...]:
        if self.rng_mode == "proof-tape" and self.rng_cursor != len(self.rng_tape):
            remaining = self.rng_tape[self.rng_cursor :]
            raise BridgeError(
                f"action {self.rng_sequence}: target consumed {self.rng_cursor} of "
                f"{len(self.rng_tape)} proof damage draws; remaining={remaining!r}"
            )
        return tuple(self.rng_used)

    def step(self) -> int:
        if self.capture_recent_pcs:
            self.recent_pcs.append(int(self.reg.PC))
        self.stack_low_water = min(self.stack_low_water, int(self.reg.SP))
        self._sample_resource_metrics()
        if (
            self.rng_mode == "proof-tape"
            and int(self.reg.PC) == int(self.sym["Battle_RollDamage"])
        ):
            return_address = self.get_word(int(self.reg.SP))
            if (
                int(self.sym["Battle_SetIdleWait"])
                <= return_address
                < int(self.sym["Battle_ClearUnitIdle"])
            ):
                # Visual idle uses the same bounded-uniform helper with a seed
                # that battle.asm swaps out and restores. It is not a damage draw.
                result = super().step()
                self.stack_low_water = min(self.stack_low_water, int(self.reg.SP))
                self._sample_resource_metrics()
                return result

            lower = self.get_word(self.sym["BattleAnlN1"])
            upper = self.get_word(self.sym["BattleAnlN2"])
            if self.rng_cursor >= len(self.rng_tape):
                raise BridgeError(
                    f"action {self.rng_sequence}: target requested an extra damage draw "
                    f"with bounds [{lower},{upper}]"
                )
            draw = self.rng_tape[self.rng_cursor]
            if (lower, upper) != (draw.lower, draw.upper):
                raise BridgeError(
                    f"action {self.rng_sequence}: damage RNG bounds differ: "
                    f"proof=[{draw.lower},{draw.upper}], target=[{lower},{upper}]"
                )
            if not (lower <= draw.value <= upper <= 0xFFFF):
                raise BridgeError(
                    f"action {self.rng_sequence}: proof damage draw is outside Z80 range: {draw!r}"
                )

            self.reg.SP = (int(self.reg.SP) + 2) & 0xFFFF
            self.reg.HL = draw.value
            self.reg.PC = return_address
            self.tstates += 10  # RET only; proof-tape metrics flag the omitted RNG routine.
            self.rng_cursor += 1
            self.rng_used.append(draw)
            self.stack_low_water = min(self.stack_low_water, int(self.reg.SP))
            self._sample_resource_metrics()
            return 10
        result = super().step()
        self.stack_low_water = min(self.stack_low_water, int(self.reg.SP))
        self._sample_resource_metrics()
        return result


class PhysicalTrackingMachine(TrackingMachine, PhysFT812Machine):
    """The same observer layered over the cycle-aware FT812 transport."""

    pass


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise BridgeError(f"{path}:{line_number}: invalid JSON: {error}") from error
            if not isinstance(record, dict):
                raise BridgeError(f"{path}:{line_number}: record is not an object")
            records.append(record)
    if not records:
        raise BridgeError(f"{path}: empty trace")
    return records


def load_reference_input(path: Path) -> ReferenceInput:
    records = load_jsonl(path)
    header = records[0]
    if header.get("schema") != "hmm2.battle.trace" or header.get("version") != 1:
        raise BridgeError(f"{path}: unsupported trace schema")
    initial = next(
        (
            record
            for record in records
            if record.get("event") == "snapshot" and record.get("phase") == "initial"
        ),
        None,
    )
    if initial is None:
        raise BridgeError(f"{path}: no initial snapshot")
    units = tuple(
        sorted(
            (dict(unit) for unit in initial.get("units", []) if unit.get("valid", False)),
            key=lambda unit: (int(unit["side"]), int(unit["slot"])),
        )
    )
    if not units or len(units) > TARGET_UNIT_LIMIT:
        raise BridgeError(
            f"reference has {len(units)} live initial units; target capacity is {TARGET_UNIT_LIMIT}"
        )
    if {int(unit["side"]) for unit in units} != {0, 1}:
        raise BridgeError("reference must contain units on both sides")

    random_by_sequence: dict[int, tuple[RandomDraw, ...]] = {}
    for record in records:
        if record.get("event") != "snapshot" or record.get("phase") != "after":
            continue
        sequence = int(record["seq"])
        parsed_draws: list[RandomDraw] = []
        for raw_draw in record.get("action", {}).get("random", []):
            if not isinstance(raw_draw, dict):
                raise BridgeError(
                    f"{path}: action {sequence} has an untagged random draw; regenerate the proof trace"
                )
            try:
                draw = RandomDraw(
                    str(raw_draw["kind"]),
                    int(raw_draw["from"]),
                    int(raw_draw["to"]),
                    int(raw_draw["value"]),
                )
            except (KeyError, TypeError, ValueError) as error:
                raise BridgeError(
                    f"{path}: action {sequence} has an invalid random draw: {raw_draw!r}"
                ) from error
            if draw.kind not in ("uniform", "damage"):
                raise BridgeError(
                    f"{path}: action {sequence} has unknown random kind {draw.kind!r}"
                )
            if not (0 <= draw.lower <= draw.value <= draw.upper <= 0xFFFFFFFF):
                raise BridgeError(
                    f"{path}: action {sequence} has out-of-range random draw {draw!r}"
                )
            parsed_draws.append(draw)
        random_by_sequence[sequence] = tuple(parsed_draws)

    return ReferenceInput(dict(header), units, random_by_sequence)


def load_roster(path: Path) -> tuple[dict[int, int], dict[int, int]]:
    canonical_to_target: dict[int, int] = {}
    target_to_canonical: dict[int, int] = {}
    with path.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            fields = line.split()
            if len(fields) != 2:
                raise BridgeError(f"{path}:{line_number}: expected two integer columns")
            canonical, target = (int(value, 0) for value in fields)
            if canonical in canonical_to_target or target in target_to_canonical:
                raise BridgeError(f"{path}:{line_number}: duplicate roster identity")
            canonical_to_target[canonical] = target
            target_to_canonical[target] = canonical
    if not canonical_to_target:
        raise BridgeError(f"{path}: empty roster map")
    return canonical_to_target, target_to_canonical


def battle_map(machine: HMM2FullZ80Emulator) -> None:
    machine.cpu_write(0x0413, BATTLE_PAGE)


def battle_byte(machine: HMM2FullZ80Emulator, name: str) -> int:
    battle_map(machine)
    return machine.get_byte(machine.sym[name])


def set_battle_byte(machine: HMM2FullZ80Emulator, name: str, value: int) -> None:
    battle_map(machine)
    machine.set_byte(machine.sym[name], value)


def set_battle_word(machine: HMM2FullZ80Emulator, name: str, value: int) -> None:
    battle_map(machine)
    machine.set_word(machine.sym[name], value)


def call_battle(
    machine: HMM2FullZ80Emulator, name: str, max_steps: int = 20_000_000
) -> int:
    battle_map(machine)
    return machine.call(machine.sym[name], max_steps=max_steps)


def patch_render_streaming(machine: HMM2FullZ80Emulator) -> None:
    """Skip only asset transport in the private emulator memory image."""
    battle_map(machine)
    for name in ("Battle_LoadFromPak", "Battle_EnsureActionCache"):
        machine.set_byte(machine.sym[name], 0xC9)  # RET


def seed_target(
    machine: TrackingMachine,
    reference: ReferenceInput,
    canonical_to_target: dict[int, int],
    *,
    initialize_platform: bool = True,
) -> tuple[dict[int, int], tuple[dict[str, Any], ...]]:
    if initialize_platform:
        machine.call(machine.sym["Platform_Init"], max_steps=12_000_000)
    battle_map(machine)
    patch_render_streaming(machine)
    machine.set_byte(machine.sym["EngagedMonIdx"], 0xFF)
    call_battle(machine, "Battle_Enter", max_steps=30_000_000)

    state = machine.sym["BattleUnitState"]
    start_counts = machine.sym["BattleStartCnt"]
    index_to_key: dict[int, int] = {}
    for index in range(TARGET_UNIT_LIMIT):
        base = state + index * UNIT_SIZE
        for offset in range(UNIT_SIZE):
            machine.set_byte(base + offset, 0)
        machine.set_word(start_counts + index * 2, 0)

    for index, unit in enumerate(reference.units):
        monster = int(unit["monster"])
        if monster not in canonical_to_target:
            raise BridgeError(f"canonical monster {monster} is absent from the Z80 roster")
        count = int(unit["count"])
        head = int(unit["head"])
        side = int(unit["side"])
        if not (0 < count <= 0xFFFF):
            raise BridgeError(
                f"unit key {unit['key']} count {count} exceeds Z80's current 16-bit storage"
            )
        if not (0 <= head < BOARD_CELLS) or side not in (0, 1):
            raise BridgeError(f"unit key {unit['key']} has an unsupported initial position")
        base = state + index * UNIT_SIZE
        machine.set_byte(base, canonical_to_target[monster])
        machine.set_byte(base + 1, head)
        machine.set_byte(base + 2, side)
        machine.set_word(base + 3, count)
        machine.set_word(start_counts + index * 2, count)
        index_to_key[index] = int(unit["key"])

    for name in ("BattleActed", "BattleRetaliated"):
        base = machine.sym[name]
        for index in range(TARGET_UNIT_LIMIT):
            machine.set_byte(base + index, 0)

    for name in (
        "BattleResult",
        "BattleMoveActive",
        "BattleAtkActive",
        "BattleRetalPhase",
        "BattleDeathActive",
        "BattleDeathPend",
        "BattleArrowActive",
        "BattleDeathThisRound",
        "BattleNoDeathRound",
    ):
        set_battle_byte(machine, name, 0)

    set_battle_byte(machine, "BattleRound", 1)
    set_battle_byte(machine, "BattleNoDeathLeft", 50)
    set_battle_byte(machine, "BattleLastSide", 0xFF)
    set_battle_byte(machine, "BattleAutoMode", 1)
    set_battle_word(machine, "BattleCombatSeed", int(reference.header["seed"]) & 0xFFFF)
    call_battle(machine, "Battle_InitHP", max_steps=3_000_000)
    call_battle(machine, "Battle_InitShots", max_steps=3_000_000)
    call_battle(machine, "Battle_NextTurn", max_steps=3_000_000)
    return index_to_key, reference.units


def result_contract(target_result: int) -> dict[str, int]:
    if target_result == 1:
        return {"attacker": 0x80, "defender": 0x01}
    if target_result == 2:
        return {"attacker": 0x01, "defender": 0x80}
    return {"attacker": 0, "defender": 0}


def target_snapshot(
    machine: TrackingMachine,
    phase: str,
    sequence: int,
    action: dict[str, Any] | None,
    index_to_key: dict[int, int],
    reference_units: tuple[dict[str, Any], ...],
    target_to_canonical: dict[int, int],
    moved_keys: set[int],
    *,
    active_override: int | None = None,
    round_override: int | None = None,
) -> dict[str, Any]:
    battle_map(machine)
    state = machine.sym["BattleUnitState"]
    active_index = machine.get_byte(machine.sym["BattleActiveUnit"])
    active_key = index_to_key.get(active_index, 0)
    if active_override is not None:
        active_key = active_override

    units: list[dict[str, Any]] = []
    board = [0] * BOARD_CELLS
    for index, reference_unit in enumerate(reference_units):
        base = state + index * UNIT_SIZE
        target_type = machine.get_byte(base)
        monster = target_to_canonical.get(target_type)
        if monster is None:
            raise BridgeError(f"target unit {index} has unknown roster type {target_type}")
        cell = machine.get_byte(base + 1)
        side = machine.get_byte(base + 2)
        count = machine.get_word(base + 3)
        initial_count = machine.get_word(machine.sym["BattleStartCnt"] + index * 2)
        hp_pool = machine.get_word(machine.sym["BattleUnitHP"] + index * 2)
        shots = machine.get_byte(machine.sym["BattleUnitShots"] + index)
        retaliated = machine.get_byte(machine.sym["BattleRetaliated"] + index) != 0
        key = index_to_key[index]
        valid = count != 0
        # OpenHMM2 keeps the last occupied cell in a dead Unit object. The
        # validity flag controls board occupancy; it does not erase identity.
        head = cell
        modes = (TR_RETALIATED if retaliated else 0) | (TR_MOVED if key in moved_keys else 0)
        if valid and 0 <= cell < BOARD_CELLS:
            board[cell] = key
        units.append(
            {
                "key": key,
                "source_uid": index,
                "side": side,
                "slot": int(reference_unit["slot"]),
                "monster": monster,
                "count": count,
                "initial_count": initial_count,
                "dead": max(0, initial_count - count),
                "hp_pool": hp_pool,
                "hp_last": None,
                "shots": shots,
                "head": head,
                "tail": -1,
                "reflect": side == 1,
                "valid": valid,
                "modes": modes,
                "effects": [],
                "target_acted": machine.get_byte(machine.sym["BattleActed"] + index) != 0,
            }
        )

    snapshot: dict[str, Any] = {
        "event": "snapshot",
        "phase": phase,
        "seq": sequence,
        "turn": round_override
        if round_override is not None
        else machine.get_byte(machine.sym["BattleRound"]),
        "active": active_key,
        "result": result_contract(machine.get_byte(machine.sym["BattleResult"])),
        "units": units,
        "board": board,
        "objects": [0] * BOARD_CELLS,
        "graveyard": [[] for _ in range(BOARD_CELLS)],
    }
    if action is not None:
        snapshot["action"] = action
    return snapshot


def action_descriptor(
    machine: TrackingMachine, actor_index: int, index_to_key: dict[int, int]
) -> dict[str, Any]:
    move_active = battle_byte(machine, "BattleMoveActive") != 0
    attack_active = battle_byte(machine, "BattleAtkActive") != 0
    pending_attack = battle_byte(machine, "BattlePendAttack") != 0
    actor_key = index_to_key.get(actor_index, 0)
    target_index = battle_byte(machine, "BattleTargetUnit")
    target_key = index_to_key.get(target_index, 0)

    if attack_active or (move_active and pending_attack):
        command_type = COMMAND_ATTACK
        arguments = [actor_index, target_index, battle_byte(machine, "BattleMoveDestCell")]
    elif move_active:
        command_type = COMMAND_MOVE
        target_key = 0
        arguments = [actor_index, battle_byte(machine, "BattleMoveDestCell")]
    else:
        command_type = COMMAND_SKIP
        target_key = 0
        arguments = [actor_index]
    return {
        "type": command_type,
        "actor": actor_key,
        "target": target_key,
        "args": arguments,
    }


def finish_target_action(machine: TrackingMachine, tick_limit: int) -> int:
    for tick in range(tick_limit + 1):
        if not battle_byte(machine, "BattleMoveActive") and not battle_byte(
            machine, "BattleAtkActive"
        ):
            return tick
        call_battle(machine, "Battle_AnimBgTick", max_steps=3_000_000)
        if battle_byte(machine, "BattleMoveActive"):
            call_battle(machine, "Battle_MoveTick", max_steps=12_000_000)
        elif battle_byte(machine, "BattleAtkActive"):
            call_battle(machine, "Battle_AtkTick", max_steps=20_000_000)
    raise BridgeError(f"target action exceeded {tick_limit} animation ticks")


def write_record(output: Any, record: dict[str, Any]) -> None:
    output.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
    output.write("\n")
    output.flush()


def emit_target_trace(
    reference_path: Path,
    output_path: Path,
    roster_path: Path,
    max_actions: int,
    tick_limit: int,
    stop_after: int,
    rng_mode: str,
) -> None:
    if max_actions <= 0 or tick_limit <= 0 or stop_after < 0:
        raise BridgeError("action and tick limits must be positive; stop-after may be zero")
    reference = load_reference_input(reference_path)
    canonical_to_target, target_to_canonical = load_roster(roster_path)
    machine = TrackingMachine(ROOT)
    try:
        index_to_key, reference_units = seed_target(machine, reference, canonical_to_target)
        moved_keys: set[int] = set()
        previous_round = battle_byte(machine, "BattleRound")
        header = dict(reference.header)
        header["source"] = "z80"
        header["capabilities"] = {
            "max_units": TARGET_UNIT_LIMIT,
            "count_bits": 16,
            "hp_pool_bits": 16,
            "heroes": False,
            "spells": False,
            "siege": False,
            "board_obstacles": False,
            "rng": "battle_lcg16" if rng_mode == "native" else "proof_damage_tape",
            "proof_rng_scope": "none" if rng_mode == "native" else "tagged_damage_draws",
        }

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="\n") as output:
            write_record(output, header)
            write_record(
                output,
                target_snapshot(
                    machine,
                    "initial",
                    0,
                    None,
                    index_to_key,
                    reference_units,
                    target_to_canonical,
                    moved_keys,
                ),
            )
            sequence = 0
            while battle_byte(machine, "BattleResult") == 0:
                if sequence >= max_actions:
                    raise BridgeError(f"target exceeded {max_actions} actions")
                current_round = battle_byte(machine, "BattleRound")
                if current_round != previous_round:
                    moved_keys.clear()
                    previous_round = current_round
                actor_index = battle_byte(machine, "BattleActiveUnit")
                actor_key = index_to_key.get(actor_index)
                if actor_key is None:
                    raise BridgeError(f"target selected unsupported unit index {actor_index}")

                next_sequence = sequence + 1
                machine.begin_action_rng(
                    rng_mode,
                    next_sequence,
                    reference.random_by_sequence.get(next_sequence, ()),
                )

                before_tstates = machine.tstates
                before_spi = sum(
                    1 for port, _ in machine.ports_out if (port & 0xFF) == 0x57
                )
                before_state = target_snapshot(
                    machine,
                    "before",
                    next_sequence,
                    None,
                    index_to_key,
                    reference_units,
                    target_to_canonical,
                    moved_keys,
                )
                call_battle(machine, "Battle_AITurn", max_steps=60_000_000)
                action = action_descriptor(machine, actor_index, index_to_key)
                before_state["action"] = action
                finish_target_action(machine, tick_limit)
                used_random = machine.end_action_rng()
                action["random"] = [
                    {
                        "kind": draw.kind,
                        "from": draw.lower,
                        "to": draw.upper,
                        "value": draw.value,
                    }
                    for draw in used_random
                ]

                sequence += 1
                moved_keys.add(actor_key)
                after_state = target_snapshot(
                    machine,
                    "after",
                    sequence,
                    action,
                    index_to_key,
                    reference_units,
                    target_to_canonical,
                    moved_keys,
                    active_override=actor_key,
                    round_override=current_round,
                )
                write_record(output, before_state)
                write_record(output, after_state)
                after_spi = sum(
                    1 for port, _ in machine.ports_out if (port & 0xFF) == 0x57
                )
                write_record(
                    output,
                    {
                        "event": "target_metrics",
                        "seq": sequence,
                        "z80_tstates": machine.tstates - before_tstates,
                        "stack_low_water": machine.stack_low_water,
                        "spi_bytes": after_spi - before_spi,
                        "pages": list(machine.mem.pages),
                        "rng_mode": rng_mode,
                        "proof_rng_draws": len(used_random),
                        "tstates_excludes_proof_rng": rng_mode == "proof-tape",
                    },
                )

                if stop_after and sequence >= stop_after:
                    break

            complete = battle_byte(machine, "BattleResult") != 0
            write_record(
                output,
                target_snapshot(
                    machine,
                    "final",
                    sequence,
                    None,
                    index_to_key,
                    reference_units,
                    target_to_canonical,
                    moved_keys,
                ),
            )
            write_record(
                output,
                {
                    "event": "summary",
                    "complete": complete,
                    "stopped_after": sequence if not complete and stop_after else 0,
                    "actions": sequence,
                    "turn": battle_byte(machine, "BattleRound"),
                    "result": result_contract(battle_byte(machine, "BattleResult")),
                },
            )
    finally:
        close = getattr(machine, "close", None)
        if close is not None:
            close()


def emit_exit_probe(
    reference_path: Path,
    output_path: Path,
    roster_path: Path,
    result: int,
    engaged_monster: int,
    max_steps: int,
    timing_mode: str,
    render_frames: int,
    prime_adventure: bool,
) -> bool:
    """Exercise the production battle->adventure boundary with an instruction watchdog."""
    if result not in (1, 2):
        raise BridgeError("exit probe result must be 1 (victory) or 2 (defeat)")
    if not (0 <= engaged_monster <= 0xFF) or max_steps <= 0 or render_frames < 0:
        raise BridgeError("exit probe arguments are outside their target ranges")

    reference = load_reference_input(reference_path)
    canonical_to_target, _ = load_roster(roster_path)
    machine = (
        PhysicalTrackingMachine(ROOT)
        if timing_mode == "physical"
        else TrackingMachine(ROOT)
    )
    try:
        if prime_adventure:
            machine.call(machine.sym["Platform_Init"], max_steps=max_steps)
            machine.input.mouse_buttons = 0xFF
            machine.set_byte(machine.sym["AdvReenter"], 0)
            machine.call(machine.sym["Adventure_Enter"], max_steps=max_steps)
        seed_target(
            machine,
            reference,
            canonical_to_target,
            initialize_platform=not prime_adventure,
        )
        machine.capture_recent_pcs = True
        machine.recent_pcs.clear()

        set_battle_byte(machine, "BattleResult", result)
        set_battle_byte(machine, "BattleResultFadeTick", 0)
        set_battle_byte(machine, "BattleResultInput", 1)
        set_battle_byte(machine, "BattleResultAnimTickC", 2)
        set_battle_byte(machine, "BattleHelpShow", 0xFF)
        machine.set_byte(machine.sym["BattleVsSorc"], 0)
        machine.set_byte(machine.sym["EngagedMonIdx"], engaged_monster)
        machine.set_byte(machine.sym["Input_KEsc"], 1)
        # Current production input.asm uses Kempston mouse active-LOW.
        machine.input.mouse_buttons = 0xFF

        before_tstates = machine.tstates
        before_spi = sum(1 for port, _ in machine.ports_out if (port & 0xFF) == 0x57)
        failure: str | None = None
        steps = 0
        completed_render_frames = 0
        stage = "exit"
        stage_resources: list[dict[str, Any]] = []
        try:
            machine.reset_resource_metrics()
            steps = machine.call(machine.sym["Battle_Update_Tramp"], max_steps=max_steps)
            stage_resources.append(machine.resource_metrics("exit"))
            for frame in range(render_frames):
                stage = f"adventure_render_{frame + 1}"
                machine.reset_resource_metrics()
                if frame != 0:
                    steps += machine.call(machine.sym["Input_Poll"], max_steps=max_steps)
                    steps += machine.call(machine.sym["Game_Update"], max_steps=max_steps)
                steps += machine.call(machine.sym["Render_Frame"], max_steps=max_steps)
                completed_render_frames += 1
                stage_resources.append(machine.resource_metrics(stage))
        except TimeoutError as error:
            failure = f"{stage}: {error}"
            stage_resources.append(machine.resource_metrics(stage))

        game_mode = machine.get_byte(machine.sym["GameMode"])
        adv_reenter = machine.get_byte(machine.sym["AdvReenter"])
        engaged_after = machine.get_byte(machine.sym["EngagedMonIdx"])
        complete = (
            failure is None
            and game_mode == 0
            and adv_reenter == 0
            and engaged_after == 0xFF
            and completed_render_frames == render_frames
        )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="\n") as output:
            write_record(
                output,
                {
                    "schema": "hmm2.scene.exit.probe",
                    "version": 1,
                    "source": "z80",
                    "max_steps": max_steps,
                    "timing": timing_mode,
                    "render_frames": render_frames,
                    "prime_adventure": prime_adventure,
                },
            )
            write_record(
                output,
                {
                    "event": "scene",
                    "phase": "before_exit",
                    "scene": "battle",
                    "result": result,
                    "engaged_monster": engaged_monster,
                },
            )
            write_record(
                output,
                {
                    "event": "scene",
                    "phase": "after_exit" if complete else ("watchdog" if failure else "incomplete"),
                    "scene": "adventure" if game_mode == 0 else "unknown",
                    "game_mode": game_mode,
                    "adv_reenter": adv_reenter,
                    "engaged_monster": engaged_after,
                    "pc": int(machine.reg.PC),
                    "sp": int(machine.reg.SP),
                    "recent_pcs": [f"{pc:04X}" for pc in machine.recent_pcs],
                    "failure": failure,
                    "stage": stage,
                    "completed_render_frames": completed_render_frames,
                },
            )
            write_record(
                output,
                {
                    "event": "target_metrics",
                    "z80_steps": steps,
                    "z80_tstates": machine.tstates - before_tstates,
                    "stack_low_water": machine.stack_low_water,
                    "spi_bytes": sum(
                        1 for port, _ in machine.ports_out if (port & 0xFF) == 0x57
                    )
                    - before_spi,
                    "pages": list(machine.mem.pages),
                    "physical_seconds": getattr(machine, "clock", None),
                    "physical_errors": list(getattr(machine, "errors", [])),
                    "resource_windows": stage_resources,
                },
            )
            write_record(output, {"event": "summary", "complete": complete})
        return complete
    finally:
        close = getattr(machine, "close", None)
        if close is not None:
            close()


def snapshots_by_phase(
    records: Iterable[dict[str, Any]], phase: str
) -> dict[int, dict[str, Any]]:
    return {
        int(record["seq"]): record
        for record in records
        if record.get("event") == "snapshot" and record.get("phase") == phase
    }


def first_difference(
    reference_path: Path, target_path: Path, allow_prefix: bool = False
) -> tuple[str, Any, Any] | None:
    reference_after = snapshots_by_phase(load_jsonl(reference_path), "after")
    target_after = snapshots_by_phase(load_jsonl(target_path), "after")
    common_sequences = sorted(reference_after.keys() & target_after.keys())
    if not common_sequences:
        return ("trace.actions", sorted(reference_after), sorted(target_after))

    unit_fields = ("monster", "count", "dead", "hp_pool", "shots", "head", "valid")
    for sequence in common_sequences:
        reference = reference_after[sequence]
        target = target_after[sequence]
        for field in ("type", "actor", "target"):
            expected = reference.get("action", {}).get(field)
            actual = target.get("action", {}).get(field)
            if expected != actual:
                return (f"action[{sequence}].{field}", expected, actual)
        for side in ("attacker", "defender"):
            expected = reference.get("result", {}).get(side)
            actual = target.get("result", {}).get(side)
            if expected != actual:
                return (f"state[{sequence}].result.{side}", expected, actual)

        reference_units = {int(unit["key"]): unit for unit in reference.get("units", [])}
        target_units = {int(unit["key"]): unit for unit in target.get("units", [])}
        if reference_units.keys() != target_units.keys():
            return (
                f"state[{sequence}].unit_keys",
                sorted(reference_units),
                sorted(target_units),
            )
        for key in sorted(reference_units):
            for field in unit_fields:
                expected = reference_units[key].get(field)
                actual = target_units[key].get(field)
                if expected != actual:
                    return (f"state[{sequence}].unit[{key}].{field}", expected, actual)

        expected_board = reference.get("board", [])
        actual_board = target.get("board", [])
        if expected_board != actual_board:
            first_cell = next(
                (
                    index
                    for index, values in enumerate(zip(expected_board, actual_board))
                    if values[0] != values[1]
                ),
                min(len(expected_board), len(actual_board)),
            )
            return (
                f"state[{sequence}].board[{first_cell}]",
                expected_board[first_cell] if first_cell < len(expected_board) else None,
                actual_board[first_cell] if first_cell < len(actual_board) else None,
            )
    if reference_after.keys() != target_after.keys():
        reference_sequences = sorted(reference_after)
        target_sequences = sorted(target_after)
        if allow_prefix and target_sequences == reference_sequences[: len(target_sequences)]:
            return None
        return ("trace.action_sequences", sorted(reference_after), sorted(target_after))
    return None


def command_target(args: argparse.Namespace) -> int:
    emit_target_trace(
        Path(args.reference),
        Path(args.output),
        Path(args.roster),
        args.max_actions,
        args.tick_limit,
        args.stop_after,
        args.rng_mode,
    )
    print(f"target trace: {args.output}")
    return 0


def command_exit_probe(args: argparse.Namespace) -> int:
    complete = emit_exit_probe(
        Path(args.reference),
        Path(args.output),
        Path(args.roster),
        args.result,
        args.engaged_monster,
        args.max_steps,
        args.timing,
        args.render_frames,
        args.prime_adventure,
    )
    print(f"exit probe: {args.output} ({'complete' if complete else 'watchdog'})")
    return 0 if complete else 1


def command_diff(args: argparse.Namespace) -> int:
    target_records = load_jsonl(Path(args.target))
    difference = first_difference(
        Path(args.reference), Path(args.target), allow_prefix=args.allow_prefix
    )
    if difference is None:
        target_summary = next(
            (record for record in reversed(target_records) if record.get("event") == "summary"),
            {},
        )
        if args.allow_prefix and not target_summary.get("complete", False):
            print(
                f"functional prefix matches through action {int(target_summary.get('actions', 0))}"
            )
            return 0
        print("functional traces match for the current comparison profile")
        return 0
    path, reference, target = difference
    print(f"FIRST_DIFFERENCE {path}")
    print(f"  proof:  {reference!r}")
    print(f"  target: {target!r}")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    target = commands.add_parser("target", help="execute Z80 and emit its trace")
    target.add_argument("--reference", required=True)
    target.add_argument("--output", required=True)
    target.add_argument(
        "--roster",
        default=str(ROOT / "Source" / "PortBridge" / "z80" / "roster_v1.map"),
    )
    target.add_argument("--max-actions", type=int, default=256)
    target.add_argument("--tick-limit", type=int, default=1024)
    target.add_argument(
        "--stop-after",
        type=int,
        default=0,
        help="stop cleanly after this many actions (0 runs until battle result)",
    )
    target.add_argument(
        "--rng-mode",
        choices=("native", "proof-tape"),
        default="native",
        help="use native Z80 RNG or inject only tagged C proof damage draws",
    )
    target.set_defaults(handler=command_target)

    exit_probe = commands.add_parser(
        "exit-probe", help="exercise battle->adventure production transition with a watchdog"
    )
    exit_probe.add_argument("--reference", required=True)
    exit_probe.add_argument("--output", required=True)
    exit_probe.add_argument(
        "--roster",
        default=str(ROOT / "Source" / "PortBridge" / "z80" / "roster_v1.map"),
    )
    exit_probe.add_argument("--result", type=int, choices=(1, 2), default=2)
    exit_probe.add_argument(
        "--engaged-monster",
        type=lambda value: int(value, 0),
        default=2,
        help="resident EngagedMonIdx value; use 0xFF for a non-map battle",
    )
    exit_probe.add_argument("--max-steps", type=int, default=5_000_000)
    exit_probe.add_argument(
        "--timing", choices=("functional", "physical"), default="functional"
    )
    exit_probe.add_argument(
        "--render-frames",
        type=int,
        default=1,
        help="execute this many adventure frames after the scene transition",
    )
    exit_probe.add_argument(
        "--prime-adventure",
        action="store_true",
        help="initialize a real adventure state before entering the controlled battle",
    )
    exit_probe.set_defaults(handler=command_exit_probe)

    diff = commands.add_parser("diff", help="report the first functional difference")
    diff.add_argument("--reference", required=True)
    diff.add_argument("--target", required=True)
    diff.add_argument(
        "--allow-prefix",
        action="store_true",
        help="accept an intentionally incomplete target trace after comparing its full prefix",
    )
    diff.set_defaults(handler=command_diff)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return int(args.handler(args))
    except (BridgeError, TimeoutError, KeyError, OSError, ValueError) as error:
        print(f"PORT_BRIDGE_ERROR: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
