#!/usr/bin/env python3
"""Pure-Python battle-reference regression for the production Z80 source.

This file is deliberately *not* a Z80 emulator and is not an Unreal proof run.
It checks finite reference mathematics (RNG, inclusive damage distribution and
OpenHMM2 turn ties) plus source-level invariants which must remain present in
the production battle ASM, its resident helpers and generated four-type tables.

Run from any directory:

    python Source/Tools/test_battle_reference.py
"""

from __future__ import annotations

import ast
from collections import Counter, deque
from dataclasses import dataclass
from pathlib import Path
import random
import re
import unittest


UINT16_SIZE = 1 << 16
UINT16_MASK = UINT16_SIZE - 1
COMBAT_SEED = 0x1DA5
MAX_TURNS_WITHOUT_DEATHS = 50
BOARD_CELLS = 99
ASM_PATH = Path(__file__).resolve().parents[1] / "ASM" / "battle.asm"
MAIN_ASM_PATH = Path(__file__).resolve().parents[1] / "ASM" / "main.asm"
GENERATED_PATH = Path(__file__).resolve().parents[1] / "ASM" / "generated_battle.inc"
GENERATED_SPEED_PATH = Path(__file__).resolve().parents[1] / "ASM" / "generated_battle_speed.inc"
PACK_PATH = Path(__file__).resolve().with_name("battle_pack.py")


def combat_lcg_next(state: int) -> int:
    """Reference for Battle_CombatRand16: state = state * 5 + 1 mod 2^16."""

    if not 0 <= state <= UINT16_MASK:
        raise ValueError("LCG state must fit uint16")
    return (state * 5 + 1) & UINT16_MASK


@dataclass(frozen=True)
class RejectionPlan:
    """Mathematical plan used by the two Battle_RollDamage paths."""

    width: int
    domain: int
    threshold: int
    accepted_values: int
    values_per_offset: int
    raw_values_per_domain_value: int


def rejection_plan(width: int) -> RejectionPlan:
    """Return exact counts for an unbiased inclusive roll of ``width`` values.

    Widths 2..256 use the high byte, whose 256 values each occur 256 times in
    one full 16-bit LCG period.  Wider ranges use the full 16-bit result.  A
    singleton interval consumes no random value, matching Battle_RollDamage.
    """

    if not 1 <= width <= UINT16_SIZE:
        raise ValueError("inclusive uint16 range width must be 1..65536")
    if width == 1:
        return RejectionPlan(width, 0, 0, 0, 1, 0)

    domain = 256 if width <= 256 else UINT16_SIZE
    threshold = domain % width
    accepted = domain - threshold
    return RejectionPlan(
        width=width,
        domain=domain,
        threshold=threshold,
        accepted_values=accepted,
        values_per_offset=accepted // width,
        raw_values_per_domain_value=256 if domain == 256 else 1,
    )


def accepted_offset_counts(width: int) -> Counter[int]:
    """Enumerate one raw domain for representative rejection-plan checks."""

    plan = rejection_plan(width)
    if width == 1:
        return Counter({0: 1})
    return Counter(value % width for value in range(plan.threshold, plan.domain))


def damage_modifier_numerator(attack_defense_delta: int) -> int:
    """OpenHMM2 modifier over denominator 20 for attack minus defense."""

    if not -128 <= attack_defense_delta <= 127:
        raise ValueError("attack-defense delta must fit the production signed byte")
    if attack_defense_delta > 0:
        return 20 + 2 * min(attack_defense_delta, 20)
    return 20 + max(attack_defense_delta, -16)


def open_damage_bound(raw: int, attack_defense_delta: int, *, melee: bool = False) -> int:
    """Current-roster CalculateDamageUnit result, capped to the Z80 uint16 pool.

    The intermediate product is intentionally wider than 16 bits.  Capping it
    before division is wrong: for example, 40000 damage at r=20 is 120000 and
    therefore caps to 65535, not floor(65535 / 20).
    """

    if not 0 <= raw <= UINT16_MASK:
        raise ValueError("raw bound must fit the current uint16 battle pool")
    numerator = damage_modifier_numerator(attack_defense_delta)
    result = raw * numerator // 20
    if melee:
        result //= 2
    return max(1, min(result, UINT16_MASK))


@dataclass(frozen=True)
class Stack:
    index: int
    side: int
    speed: int


class OpenTieScheduler:
    """Small reference model of OpenHMM2's alternating equal-speed rule."""

    def __init__(self, stacks: tuple[Stack, ...]) -> None:
        if not stacks:
            raise ValueError("at least one stack is required")
        if any(stack.side not in (0, 1) for stack in stacks):
            raise ValueError("this port models the two battle sides 0 and 1")
        self.stacks = stacks
        self.acted: set[int] = set()
        self.last_side = 0xFF
        self.round = 1

    def _side_candidate(self, side: int) -> Stack | None:
        candidates = (
            stack
            for stack in self.stacks
            if stack.side == side
            and stack.index not in self.acted
            and stack.speed > 0
        )
        # Highest speed, then the first/lower production stack index per army.
        return min(candidates, key=lambda stack: (-stack.speed, stack.index), default=None)

    def next_turn(self) -> tuple[int, int]:
        while True:
            side0 = self._side_candidate(0)
            side1 = self._side_candidate(1)
            if side0 is None and side1 is None:
                self.acted.clear()
                self.round += 1
                continue
            if side0 is None:
                chosen = side1
            elif side1 is None:
                chosen = side0
            elif side0.speed > side1.speed:
                chosen = side0
            elif side1.speed > side0.speed:
                chosen = side1
            else:
                preferred_side = (self.last_side + 1) & 1
                chosen = side0 if preferred_side == 0 else side1

            assert chosen is not None
            self.acted.add(chosen.index)
            self.last_side = chosen.side
            return chosen.index, self.round


@dataclass(frozen=True)
class ActiveTurnGate:
    active_index: int
    auto_mode: bool
    ai_controls: bool
    action_consumed: bool


class NoDeathsLimit:
    """Reference for resident ``Battle_CheckNoDeathAuto``.

    Open's planner checks the limit when it owns an attacking-side turn, not in
    ``Battle_NextTurn``.  The first side0 Auto turn records a baseline.  Each
    later *consecutive* round without casualties decrements once, while another
    side0 stack in the same round does nothing.  Reaching zero hands the already
    selected side0 turn to the human without consuming it.
    """

    def __init__(self) -> None:
        self.remaining = MAX_TURNS_WITHOUT_DEATHS
        self.death_this_round = False
        self.last_checked_round = 0

    def record_killed_creatures(self, killed: int) -> None:
        if killed < 0:
            raise ValueError("killed creature count cannot be negative")
        if killed:
            self.death_this_round = True

    def enable_auto(self) -> None:
        # The next side0 Auto turn takes a fresh baseline.  Remaining is not
        # reset here: zero is terminal for this battle, just like the resident
        # helper's early BattleNoDeathLeft check.
        self.death_this_round = False
        self.last_checked_round = 0

    def gate_active_turn(
        self,
        *,
        active_index: int,
        active_side: int,
        round_no: int,
        auto_mode: bool,
    ) -> ActiveTurnGate:
        if active_side not in (0, 1):
            raise ValueError("active side must be 0 or 1")
        if not 1 <= round_no <= 255:
            raise ValueError("production battle round must be 1..255")

        ai_controls = auto_mode or active_side == 1
        if not ai_controls:
            return ActiveTurnGate(active_index, auto_mode, False, False)

        # Defender AI keeps its turn but never owns or updates Open's attacking
        # hero no-death planner counter.
        if active_side == 1:
            return ActiveTurnGate(active_index, auto_mode, True, False)

        if self.remaining == 0:
            return ActiveTurnGate(active_index, False, False, False)

        if self.last_checked_round == round_no:
            # A later side0 stack in this round must neither double-decrement nor
            # clear a casualty recorded after the first side0 stack acted.
            return ActiveTurnGate(active_index, auto_mode, True, False)

        consecutive = self.last_checked_round + 1 == round_no
        if (
            self.last_checked_round == 0
            or not consecutive
            or self.death_this_round
        ):
            self.remaining = MAX_TURNS_WITHOUT_DEATHS
        else:
            self.remaining -= 1

        self.last_checked_round = round_no
        self.death_this_round = False
        if self.remaining == 0:
            return ActiveTurnGate(active_index, False, False, False)
        return ActiveTurnGate(
            active_index=active_index,
            auto_mode=auto_mode,
            ai_controls=True,
            action_consumed=False,
        )


def fixed_sparse_mask_scan(mask: int, unit_count: int = 4) -> tuple[int, ...]:
    """Finite model of the fixed ``Battle_AIArcMeleePick`` candidate loop.

    ``stored_index = current`` deliberately occurs before testing a sparse mask
    bit.  The production ``.mpNext`` reloads that stored value, increments it,
    and therefore advances for both set and unset bits.
    """

    if not 0 <= mask < (1 << unit_count):
        raise ValueError("mask does not fit the candidate count")
    current = 0
    visited: list[int] = []
    iterations = 0
    while current < unit_count:
        stored_index = current
        if mask & (1 << current):
            visited.append(current)
        current = stored_index + 1
        iterations += 1
        if iterations > unit_count:  # pragma: no cover - explicit hang sentinel
            raise AssertionError("sparse candidate loop did not advance")
    return tuple(visited)


def flying_reach(origin: int, occupied: set[int]) -> tuple[int, ...]:
    """OpenHMM2 flying-path costs for the port's 99-cell battlefield.

    A flying unit can reach every free landing cell at cost 1.  Intermediate
    blockers, geometric distance and the unit's ordinary speed do not matter.
    The unit's own origin remains the production sentinel 0xFF.
    """

    if not 0 <= origin < BOARD_CELLS:
        raise ValueError("origin must be a battlefield cell")
    if any(not 0 <= cell < BOARD_CELLS for cell in occupied):
        raise ValueError("occupied cells must be battlefield cells")
    reach = [0 if cell in occupied else 1 for cell in range(BOARD_CELLS)]
    reach[origin] = 0xFF
    return tuple(reach)


def defense_rough_gate_rejects(
    *, is_flying: bool, any_immediate: bool, distance: int, speed: int
) -> bool:
    """Open melee-defense two-turn gate, including its flying exemption."""

    if distance < 0 or speed < 0:
        raise ValueError("distance and speed must be non-negative")
    return any_immediate and not is_flying and distance > speed * 2


def cautious_path_destination(
    path: tuple[int, ...], threats: tuple[int, ...], *, is_flying: bool
) -> int:
    """Reference for the cautious stop; a flying path is one direct landing."""

    if not path or len(path) != len(threats):
        raise ValueError("path and threat vectors must be equally non-empty")
    if is_flying:
        if len(path) != 1:
            raise ValueError("the Open one-cell flying path has one landing step")
        return path[0]
    lowest = min(threats)
    return next(cell for cell, threat in zip(reversed(path), reversed(threats)) if threat == lowest)


OPEN_BFS_ADJ_COLUMNS = (0, 1, 3, 5, 4, 2)


def battle_adj_record(cell: int) -> tuple[int, int, int, int, int, int]:
    """Return production TL,TR,L,R,BL,BR adjacency, using 0xFF at edges."""

    if not 0 <= cell < BOARD_CELLS:
        raise ValueError("cell must be on the 11x9 battlefield")
    row, column = divmod(cell, 11)
    missing = 0xFF

    if row == 0:
        top_left = top_right = missing
    elif row & 1:
        top_left = cell - 12 if column > 0 else missing
        top_right = cell - 11
    else:
        top_left = cell - 11
        top_right = cell - 10 if column < 10 else missing

    left = cell - 1 if column > 0 else missing
    right = cell + 1 if column < 10 else missing

    if row == 8:
        bottom_left = bottom_right = missing
    elif row & 1:
        bottom_left = cell + 10 if column > 0 else missing
        bottom_right = cell + 11
    else:
        bottom_left = cell + 11
        bottom_right = cell + 12 if column < 10 else missing

    return top_left, top_right, left, right, bottom_left, bottom_right


def battle_neighbors(cell: int) -> tuple[int, ...]:
    """Valid neighbors in the exact deterministic BattleAdjTab order."""

    return tuple(neighbor for neighbor in battle_adj_record(cell) if neighbor != 0xFF)


def open_bfs_neighbors(cell: int) -> tuple[int, ...]:
    """OpenHMM2 ``GetAroundIndexes`` order: TL, TR, R, BR, BL, L."""

    adjacency = battle_adj_record(cell)
    return tuple(
        adjacency[column]
        for column in OPEN_BFS_ADJ_COLUMNS
        if adjacency[column] != 0xFF
    )


@dataclass(frozen=True)
class OpenBfsMap:
    """Explicit one-cell walker result matching OpenHMM2's FIFO pathfinder."""

    reach: tuple[int, ...]
    parent: tuple[int, ...]
    discovery_rank: tuple[int, ...]


def open_bfs(origin: int, occupied: set[int]) -> OpenBfsMap:
    """Run the literal FIFO traversal used by OpenHMM2's BattlePathfinder.

    Nodes are dequeued in discovery order, and each node expands neighbors in
    ``CellDirection`` order TL, TR, R, BR, BL, L.  The first discovery fixes
    ``BattleNode::_from``; an equal-cost route never replaces that parent.
    """

    if not 0 <= origin < BOARD_CELLS:
        raise ValueError("origin must be a battlefield cell")
    if any(not 0 <= cell < BOARD_CELLS for cell in occupied):
        raise ValueError("occupied cells must be battlefield cells")

    blocked = set(occupied)
    blocked.discard(origin)
    reach = [0] * BOARD_CELLS
    parent = [0xFF] * BOARD_CELLS
    discovery_rank = [0] * BOARD_CELLS
    reach[origin] = 0xFF
    discovery_rank[origin] = 1
    next_rank = 2
    pending = deque([origin])

    while pending:
        source = pending.popleft()
        source_cost = 0 if source == origin else reach[source]
        for neighbor in open_bfs_neighbors(source):
            if neighbor in blocked or reach[neighbor] != 0:
                continue
            reach[neighbor] = source_cost + 1
            parent[neighbor] = source
            discovery_rank[neighbor] = next_rank
            next_rank += 1
            pending.append(neighbor)

    return OpenBfsMap(tuple(reach), tuple(parent), tuple(discovery_rank))


def rank_map_from_reach(origin: int, reach: tuple[int, ...]) -> tuple[int, ...]:
    """Model the Z80 discovery-rank overlay built over its distance flood.

    The ordinary production flood identifies the connected free cells.  The
    rank builder then walks already-ranked sources in increasing rank and
    admits their still-unranked reachable neighbors in Open direction order.
    This is a byte-rank representation of the FIFO queue, without 99 parent
    bytes. ``Battle_ReachParent`` selects the adjacent node with the smallest
    nonzero discovery rank.
    """

    if not 0 <= origin < BOARD_CELLS:
        raise ValueError("origin must be a battlefield cell")
    if len(reach) != BOARD_CELLS or reach[origin] != 0xFF:
        raise ValueError("reach must be a 99-cell flood rooted at origin")

    ranks = [0] * BOARD_CELLS
    ranks[origin] = 1
    source_rank = 1
    next_rank = 2
    while source_rank < next_rank:
        try:
            source = ranks.index(source_rank)
        except ValueError as error:  # pragma: no cover - rank-contiguity sentinel
            raise AssertionError("discovery ranks are not contiguous") from error
        for neighbor in open_bfs_neighbors(source):
            if ranks[neighbor] != 0 or reach[neighbor] == 0:
                continue
            ranks[neighbor] = next_rank
            next_rank += 1
        source_rank += 1

    return tuple(ranks)


def rank_map_parent(
    origin: int,
    cell: int,
    reach: tuple[int, ...],
    discovery_rank: tuple[int, ...],
) -> int:
    """Reference for ``Battle_ReachParent``: least-rank cost-1 neighbor."""

    if not 0 <= cell < BOARD_CELLS:
        raise ValueError("cell must be on the battlefield")
    if len(reach) != BOARD_CELLS or len(discovery_rank) != BOARD_CELLS:
        raise ValueError("reach and rank tables must cover the battlefield")
    if cell == origin or reach[cell] == 0:
        return 0xFF

    candidates = (
        neighbor
        for neighbor in battle_neighbors(cell)
        if discovery_rank[neighbor] != 0
    )
    return min(candidates, key=discovery_rank.__getitem__, default=0xFF)


def walker_flood(
    origin: int, occupied: set[int], *, max_depth: int = BOARD_CELLS - 1
) -> tuple[int, ...]:
    """Full-depth production walker flood: 0=unreachable, 0xFF=origin."""

    if not 0 <= origin < BOARD_CELLS:
        raise ValueError("origin must be a battlefield cell")
    if any(not 0 <= cell < BOARD_CELLS for cell in occupied):
        raise ValueError("occupied cells must be battlefield cells")
    if not 0 <= max_depth < BOARD_CELLS:
        raise ValueError("flood depth must be 0..98")

    blocked = set(occupied)
    blocked.add(origin)
    reach = [0] * BOARD_CELLS
    reach[origin] = 0xFF
    for depth in range(1, max_depth + 1):
        source_depth = 0xFF if depth == 1 else depth - 1
        expanded = False
        for cell in range(BOARD_CELLS):
            if reach[cell] != source_depth:
                continue
            for neighbor in battle_neighbors(cell):
                if neighbor in blocked or reach[neighbor] != 0:
                    continue
                reach[neighbor] = depth
                expanded = True
        if not expanded and source_depth != 0xFF:
            break
    return tuple(reach)


def has_reachable_adjacent(cell: int, reach: tuple[int, ...]) -> bool:
    """Reference for Battle_CellAdjReachEn (origin 0xFF is reachable)."""

    return any(reach[neighbor] != 0 for neighbor in battle_neighbors(cell))


def speed_limited_reach(reach: tuple[int, ...], speed: int) -> tuple[int, ...]:
    """Expected shading buffer after restoring the ordinary active-unit flood."""

    if not 0 <= speed <= 98:
        raise ValueError("walker speed must fit the production flood")
    return tuple(
        value if value == 0xFF or 1 <= value <= speed else 0 for value in reach
    )


def min_reach_adjacent(target: int, reach: tuple[int, ...]) -> tuple[int, int]:
    """Reference for Battle_MinReachAdj: strict '<' preserves first equal cell."""

    if len(reach) != BOARD_CELLS:
        raise ValueError("reach table must cover the battlefield")
    best_cost = best_cell = 0xFF
    for cell in battle_neighbors(target):
        encoded_cost = reach[cell]
        if encoded_cost == 0:
            continue
        cost = 0 if encoded_cost == 0xFF else encoded_cost
        if cost < best_cost:
            best_cost, best_cell = cost, cell
    return best_cost, best_cell


@dataclass(frozen=True)
class ApproachCandidate:
    index: int
    cell: int
    threat: int


@dataclass(frozen=True)
class ApproachPick:
    index: int
    distance: int
    goal: int


def pick_path_approach(
    reach: tuple[int, ...], candidates: tuple[ApproachCandidate, ...]
) -> ApproachPick | None:
    """Select max threat/path-distance; exact ratio ties take the later enemy."""

    best: ApproachPick | None = None
    best_threat = 0
    for candidate in candidates:
        distance, goal = min_reach_adjacent(candidate.cell, reach)
        if distance in (0, 0xFF):
            continue
        if (
            best is None
            or candidate.threat * best.distance >= best_threat * distance
        ):
            best = ApproachPick(candidate.index, distance, goal)
            best_threat = candidate.threat
    return best


def rank_map_move_endpoint(
    origin: int,
    goal: int,
    reach: tuple[int, ...],
    discovery_rank: tuple[int, ...],
    speed: int,
) -> int:
    """Backtrack the rank-map parent chain to this turn's exact endpoint."""

    if not 0 <= speed <= 98:
        raise ValueError("walker speed must fit the production flood")
    current = goal
    while True:
        encoded_cost = reach[current]
        if encoded_cost == 0:
            return origin
        cost = 0 if encoded_cost == 0xFF else encoded_cost
        if cost <= speed:
            return current
        parent = rank_map_parent(origin, current, reach, discovery_rank)
        if parent == 0xFF:
            raise AssertionError("full flood has no rank-map parent")
        current = parent


def closest_turn_cell(
    origin: int,
    goal: int,
    full_reach: tuple[int, ...],
    current_reach: tuple[int, ...],
    discovery_rank: tuple[int, ...],
) -> int:
    """Model resident ``Battle_ClosestTurnCell`` after Reach restoration."""

    if full_reach[goal] == 0:
        raise ValueError("goal must be reachable in principle")
    current = goal
    while current_reach[current] == 0:
        current = rank_map_parent(origin, current, full_reach, discovery_rank)
        if current == 0xFF:
            raise AssertionError("full-reachable goal has no ranked parent")
    return current


def open_bfs_move_endpoint(
    origin: int, goal: int, path_map: OpenBfsMap, speed: int
) -> int:
    """Literal ``buildPath`` endpoint for a one-cell OpenHMM2 walker."""

    if not 0 <= speed <= 98:
        raise ValueError("walker speed must fit the production flood")
    current = goal
    while True:
        encoded_cost = path_map.reach[current]
        if encoded_cost == 0:
            return origin
        cost = 0 if encoded_cost == 0xFF else encoded_cost
        if cost <= speed:
            return current
        current = path_map.parent[current]
        if current == 0xFF:
            raise AssertionError("Open BFS reachable node has no parent")


def battle_hex_distance(first: int, second: int) -> int:
    """Reference for Battle_GetDistance on the staggered 11x9 grid."""

    first_row, first_column = divmod(first, 11)
    second_row, second_column = divmod(second, 11)
    first_u = first_column + first_row // 2
    second_u = second_column + second_row // 2
    delta_row = second_row - first_row
    delta_u = second_u - first_u
    if (delta_row < 0) == (delta_u < 0):
        return max(abs(delta_row), abs(delta_u))
    return abs(delta_row) + abs(delta_u)


@dataclass(frozen=True)
class MeleeOutcomeCandidate:
    defender: int
    cell: int
    position_value: int
    threat: int


@dataclass(frozen=True)
class FullMeleeOutcomeCandidate:
    """BestAttackOutcome candidate with Open's immediate/future primary key."""

    defender: int
    cell: int
    position_value: int
    threat: int
    status: int  # 1=future, 2=canAttackImmediately


def choose_melee_outcome(
    attacker_cell: int, candidates: tuple[MeleeOutcomeCandidate, ...]
) -> MeleeOutcomeCandidate | None:
    """Reference for the production pv/threat/same-defender-nearest ordering."""

    best: MeleeOutcomeCandidate | None = None
    for candidate in candidates:
        if best is None:
            best = candidate
            continue
        if candidate.position_value != best.position_value:
            if candidate.position_value > best.position_value:
                best = candidate
            continue
        if candidate.threat != best.threat:
            if candidate.threat > best.threat:
                best = candidate
            continue
        if (
            candidate.defender == best.defender
            and battle_hex_distance(attacker_cell, candidate.cell)
            < battle_hex_distance(attacker_cell, best.cell)
        ):
            best = candidate
    return best


def choose_full_melee_outcome(
    attacker_cell: int, candidates: tuple[FullMeleeOutcomeCandidate, ...]
) -> FullMeleeOutcomeCandidate | None:
    """Reference for ``BattleMBOFound`` ordering in full-Reach mode."""

    best: FullMeleeOutcomeCandidate | None = None
    for candidate in candidates:
        if candidate.status not in (1, 2):
            raise ValueError("candidate status must be future(1) or immediate(2)")
        if best is None or candidate.status > best.status:
            best = candidate
            continue
        if candidate.status < best.status:
            continue
        if candidate.position_value != best.position_value:
            if candidate.position_value > best.position_value:
                best = candidate
            continue
        if candidate.threat != best.threat:
            if candidate.threat > best.threat:
                best = candidate
            continue
        if (
            candidate.defender == best.defender
            and battle_hex_distance(attacker_cell, candidate.cell)
            < battle_hex_distance(attacker_cell, best.cell)
        ):
            best = candidate
    return best


def source_block(
    source: str,
    label: str,
    next_label: str,
    *,
    source_path: Path = ASM_PATH,
) -> str:
    """Extract the text between two global ASM labels."""

    start = re.search(rf"(?m)^{re.escape(label)}:\s*(?:;[^\n]*)?$", source)
    end = re.search(rf"(?m)^{re.escape(next_label)}:\s*(?:;[^\n]*)?$", source)
    if start is None or end is None or end.start() <= start.end():
        raise AssertionError(f"cannot extract {label}..{next_label} from {source_path}")
    return source[start.end() : end.start()]


def asm_data_value_count(source: str, label: str, next_label: str) -> int:
    """Count comma-separated DEFB values in a generated metadata table."""

    count = 0
    for line in source_block(
        source, label, next_label, source_path=GENERATED_PATH
    ).splitlines():
        code = line.split(";", 1)[0].strip()
        match = re.match(r"(?i)^DEFB\s+(.+)$", code)
        if match:
            count += len(match.group(1).split(","))
    return count


def asm_numeric_data_values(source: str, label: str, next_label: str) -> tuple[int, ...]:
    """Read numeric DEFB values from one generated table."""

    values: list[int] = []
    for line in source_block(
        source, label, next_label, source_path=GENERATED_PATH
    ).splitlines():
        code = line.split(";", 1)[0].strip()
        match = re.match(r"(?i)^DEFB\s+(.+)$", code)
        if not match:
            continue
        for token in match.group(1).split(","):
            token = token.strip()
            values.append(int(token[1:], 16) if token.startswith("#") else int(token))
    return tuple(values)


def python_literal_assignment(source: str, name: str):
    """Read one literal module assignment without importing its build script."""

    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(target, ast.Name) and target.id == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"literal assignment {name} not found in {PACK_PATH}")


def canonical_lines(source: str) -> list[str]:
    """Strip comments/local labels and normalize ASM for stable invariants."""

    result: list[str] = []
    for line in source.splitlines():
        code = line.split(";", 1)[0].strip()
        if not code:
            continue
        if ":" in code:
            code = code.split(":", 1)[1].strip()
        if code:
            result.append(re.sub(r"\s+", "", code).upper())
    return result


def code_without_comments(source: str) -> str:
    return "\n".join(line.split(";", 1)[0] for line in source.splitlines())


def assert_ordered(test: unittest.TestCase, lines: list[str], *needles: str) -> None:
    """Assert that normalized instructions occur in the requested order."""

    cursor = 0
    for needle in needles:
        canonical = re.sub(r"\s+", "", needle).upper()
        try:
            cursor = lines.index(canonical, cursor) + 1
        except ValueError as exc:
            test.fail(f"missing/out-of-order ASM marker: {needle}")
            raise AssertionError from exc  # pragma: no cover


class BattleReferenceMathTests(unittest.TestCase):
    def test_combat_lcg_has_full_uint16_period(self) -> None:
        seen = bytearray(UINT16_SIZE)
        state = COMBAT_SEED
        high_byte_counts = [0] * 256
        for _ in range(UINT16_SIZE):
            self.assertEqual(seen[state], 0, f"LCG repeated early at {state:#06x}")
            seen[state] = 1
            high_byte_counts[state >> 8] += 1
            state = combat_lcg_next(state)

        self.assertEqual(state, COMBAT_SEED)
        self.assertTrue(all(seen))
        self.assertEqual(high_byte_counts, [256] * 256)

    def test_rejection_counts_are_uniform_for_every_feasible_width(self) -> None:
        singleton = rejection_plan(1)
        self.assertEqual(singleton.domain, 0)  # min == max consumes no RNG

        for width in range(2, UINT16_SIZE + 1):
            with self.subTest(width=width):
                plan = rejection_plan(width)
                self.assertEqual(plan.threshold, plan.domain % width)
                self.assertEqual(plan.accepted_values % width, 0)
                self.assertEqual(plan.values_per_offset, plan.domain // width)
                self.assertEqual(
                    plan.values_per_offset * width,
                    plan.accepted_values,
                )

                # Counts over one complete 16-bit LCG period.  The narrow path
                # sees each high-byte domain value exactly 256 times.
                per_output = plan.values_per_offset * plan.raw_values_per_domain_value
                total_accepted = plan.accepted_values * plan.raw_values_per_domain_value
                self.assertEqual(per_output * width, total_accepted)

    def test_representative_offset_maps_match_the_mathematical_counts(self) -> None:
        for width in (1, 2, 3, 7, 10, 255, 256, 257, 1000, 32768, 65535, 65536):
            with self.subTest(width=width):
                counts = accepted_offset_counts(width)
                plan = rejection_plan(width)
                self.assertEqual(set(counts), set(range(width)))
                self.assertEqual(set(counts.values()), {plan.values_per_offset})

    def test_open_damage_modifier_bounds_for_r_minus20_through_25(self) -> None:
        expected = (
            [4] * 5
            + list(range(5, 20))
            + [20]
            + list(range(22, 61, 2))
            + [60] * 5
        )
        actual = [damage_modifier_numerator(r) for r in range(-20, 26)]
        self.assertEqual(actual, expected)

        for r in range(-20, 26):
            numerator = damage_modifier_numerator(r)
            for raw in (0, 1, 19, 20, 21, 1000, 21845, 21846, 40000, 65535):
                with self.subTest(r=r, raw=raw):
                    exact = raw * numerator // 20
                    self.assertEqual(open_damage_bound(raw, r), max(1, min(exact, 65535)))
                    self.assertEqual(
                        open_damage_bound(raw, r, melee=True),
                        max(1, min(exact // 2, 65535)),
                    )

    def test_large_damage_uses_wide_product_then_caps_the_result(self) -> None:
        self.assertEqual(open_damage_bound(40000, 20), 65535)
        self.assertEqual(open_damage_bound(21845, 20), 65535)
        self.assertEqual(open_damage_bound(65535, 10), 65535)
        self.assertEqual(open_damage_bound(65535, 0), 65535)
        self.assertEqual(open_damage_bound(65535, -1), 62258)
        self.assertEqual(open_damage_bound(65535, -16), 13107)
        self.assertEqual(open_damage_bound(65535, -20), 13107)
        self.assertEqual(open_damage_bound(65535, -16, melee=True), 6553)
        self.assertEqual(open_damage_bound(0, -20), 1)

    def test_current_four_stack_equal_speed_order_and_new_round(self) -> None:
        # Current production slots are side0 idx0/1 and side1 idx2/3.
        stacks = tuple(Stack(index, side, 2) for index, side in enumerate((0, 0, 1, 1)))
        scheduler = OpenTieScheduler(stacks)
        turns = [scheduler.next_turn() for _ in range(8)]

        self.assertEqual([index for index, _round in turns], [0, 2, 1, 3] * 2)
        self.assertEqual([round_no for _index, round_no in turns], [1] * 4 + [2] * 4)
        self.assertEqual(scheduler.last_side, 1)

    def test_all_acted_starts_a_new_round_without_changing_tie_preference(self) -> None:
        stacks = tuple(Stack(index, side, 2) for index, side in enumerate((0, 0, 1, 1)))
        scheduler = OpenTieScheduler(stacks)
        scheduler.acted = {0, 1, 2, 3}
        scheduler.last_side = 1

        self.assertEqual(scheduler.next_turn(), (0, 2))

    def test_no_death_helper_takes_baseline_then_decrements_once_per_round(self) -> None:
        limiter = NoDeathsLimit()
        self.assertEqual(limiter.remaining, 50)

        baseline = limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=1, auto_mode=True
        )
        self.assertTrue(baseline.ai_controls)
        self.assertEqual(limiter.remaining, 50)
        self.assertEqual(limiter.last_checked_round, 1)

        # A second attacking stack in the same round is not a second planner
        # turn and cannot double-decrement.
        limiter.gate_active_turn(
            active_index=1, active_side=0, round_no=1, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 50)

        for round_no, expected in zip(range(2, 52), range(49, -1, -1)):
            gate = limiter.gate_active_turn(
                active_index=0,
                active_side=0,
                round_no=round_no,
                auto_mode=True,
            )
            self.assertEqual(limiter.remaining, expected)
            self.assertEqual(gate.ai_controls, expected != 0)
            limiter.gate_active_turn(
                active_index=1,
                active_side=0,
                round_no=round_no,
                auto_mode=gate.auto_mode,
            )
            self.assertEqual(limiter.remaining, expected)

    def test_any_killed_creature_resets_limit_at_next_side0_check(self) -> None:
        limiter = NoDeathsLimit()
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=1, auto_mode=True
        )
        for round_no in range(2, 12):
            limiter.gate_active_turn(
                active_index=0,
                active_side=0,
                round_no=round_no,
                auto_mode=True,
            )
        self.assertEqual(limiter.remaining, 40)

        limiter.record_killed_creatures(1)  # a casualty, not necessarily stack death
        limiter.record_killed_creatures(7)
        self.assertTrue(limiter.death_this_round)
        self.assertEqual(limiter.remaining, 40)

        # A same-round side0 stack cannot consume or erase this flag.
        limiter.gate_active_turn(
            active_index=1, active_side=0, round_no=11, auto_mode=True
        )
        self.assertTrue(limiter.death_this_round)
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=12, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 50)
        self.assertFalse(limiter.death_this_round)

        limiter.record_killed_creatures(0)
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=13, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 49)

    def test_zero_no_death_limit_is_terminal_even_after_a_casualty(self) -> None:
        limiter = NoDeathsLimit()
        limiter.remaining = 0
        limiter.record_killed_creatures(1)
        gate = limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=7, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 0)
        self.assertFalse(gate.auto_mode)
        self.assertFalse(gate.ai_controls)

    def test_manual_rounds_do_not_spend_auto_no_death_baseline(self) -> None:
        limiter = NoDeathsLimit()
        for round_no in range(1, 101):
            if round_no % 7 == 0:
                limiter.record_killed_creatures(1)
            manual = limiter.gate_active_turn(
                active_index=0,
                active_side=0,
                round_no=round_no,
                auto_mode=False,
            )
            self.assertEqual(limiter.remaining, 50)
            self.assertFalse(manual.ai_controls)
            self.assertEqual(limiter.last_checked_round, 0)

        limiter.enable_auto()
        first_auto_turn = limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=100, auto_mode=True
        )
        self.assertTrue(first_auto_turn.auto_mode)
        self.assertTrue(first_auto_turn.ai_controls)
        self.assertEqual(limiter.remaining, 50)

        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=101, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 49)

    def test_manual_round_gap_takes_a_new_auto_baseline(self) -> None:
        limiter = NoDeathsLimit()
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=1, auto_mode=True
        )
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=2, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 49)

        # No attacking planner checks in rounds 3/4: round 5 is a baseline,
        # rather than charging three unseen rounds at once.
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=5, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 50)
        self.assertEqual(limiter.last_checked_round, 5)

    def test_defender_casualty_before_first_auto_enable_is_only_the_baseline(self) -> None:
        limiter = NoDeathsLimit()
        limiter.record_killed_creatures(3)
        self.assertTrue(limiter.death_this_round)
        self.assertEqual(limiter.remaining, 50)

        limiter.enable_auto()
        self.assertFalse(limiter.death_this_round)
        self.assertEqual(limiter.remaining, 50)
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=7, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 50)
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=8, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 49)

    def test_defender_kill_before_attacker_in_new_round_resets_limit(self) -> None:
        limiter = NoDeathsLimit()
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=1, auto_mode=True
        )
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=2, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 49)

        limiter.record_killed_creatures(1)
        defender = limiter.gate_active_turn(
            active_index=2, active_side=1, round_no=3, auto_mode=True
        )
        self.assertTrue(defender.ai_controls)
        self.assertEqual(limiter.remaining, 49)
        self.assertTrue(limiter.death_this_round)

        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=3, auto_mode=True
        )
        self.assertEqual(limiter.remaining, 50)
        self.assertFalse(limiter.death_this_round)

    def test_enabling_auto_cannot_revive_a_terminal_zero_limit(self) -> None:
        limiter = NoDeathsLimit()
        limiter.remaining = 0
        limiter.record_killed_creatures(1)
        limiter.enable_auto()
        self.assertEqual(limiter.remaining, 0)
        self.assertFalse(limiter.death_this_round)

        gate = limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=1, auto_mode=True
        )
        self.assertFalse(gate.auto_mode)
        self.assertFalse(gate.ai_controls)
        self.assertFalse(gate.action_consumed)

    def test_zero_limit_hands_same_side0_auto_turn_to_human(self) -> None:
        limiter = NoDeathsLimit()
        limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=1, auto_mode=True
        )
        for round_no in range(2, 51):
            limiter.gate_active_turn(
                active_index=0,
                active_side=0,
                round_no=round_no,
                auto_mode=True,
            )
        self.assertEqual(limiter.remaining, 1)

        # The scheduler has already selected idx0.  The limiter only changes
        # ownership of that exact turn; it does not execute SKIP/EndTurn.
        gate = limiter.gate_active_turn(
            active_index=0, active_side=0, round_no=51, auto_mode=True
        )
        self.assertEqual(gate.active_index, 0)
        self.assertFalse(gate.auto_mode)
        self.assertFalse(gate.ai_controls)
        self.assertFalse(gate.action_consumed)
        self.assertEqual(limiter.remaining, 0)

    def test_zero_limit_waits_for_side0_and_does_not_affect_manual_mode(self) -> None:
        limiter = NoDeathsLimit()
        limiter.remaining = 0

        defender = limiter.gate_active_turn(
            active_index=2, active_side=1, round_no=9, auto_mode=True
        )
        self.assertTrue(defender.auto_mode)
        self.assertTrue(defender.ai_controls)
        self.assertEqual(defender.active_index, 2)
        self.assertFalse(defender.action_consumed)

        manual = limiter.gate_active_turn(
            active_index=1, active_side=0, round_no=9, auto_mode=False
        )
        self.assertFalse(manual.auto_mode)
        self.assertFalse(manual.ai_controls)
        self.assertEqual(manual.active_index, 1)
        self.assertFalse(manual.action_consumed)

    def test_fixed_sparse_archer_scan_terminates_for_every_four_bit_mask(self) -> None:
        for mask in range(1 << 4):
            with self.subTest(mask=mask):
                self.assertEqual(
                    fixed_sparse_mask_scan(mask),
                    tuple(index for index in range(4) if mask & (1 << index)),
                )

    def test_path_model_adjacency_is_exactly_the_generated_99_by_6_table(self) -> None:
        generated_source = GENERATED_SPEED_PATH.read_text(encoding="utf-8")
        generated = asm_numeric_data_values(
            generated_source, "GDBattleAdjTab", "GDBattleAdjTabEnd"
        )
        expected = tuple(
            neighbor
            for cell in range(BOARD_CELLS)
            for neighbor in battle_adj_record(cell)
        )
        self.assertEqual(len(generated), BOARD_CELLS * 6)
        self.assertEqual(generated, expected)

    def test_obstacle_detour_changes_equal_threat_target_priority(self) -> None:
        # Four-stack-feasible layout: active@0, enemies@2/@14, blocker@1.
        # Without the blocker enemy@2 has path cost 1 versus 2 and wins.  The
        # blocker forces its approach through cell13, making both costs 2; the
        # exact Open ratio tie then deliberately updates to later enemy idx3.
        candidates = (
            ApproachCandidate(index=1, cell=2, threat=100),
            ApproachCandidate(index=3, cell=14, threat=100),
        )
        direct = walker_flood(0, {2, 14})
        self.assertEqual(min_reach_adjacent(2, direct), (1, 1))
        self.assertEqual(min_reach_adjacent(14, direct), (2, 13))
        self.assertEqual(pick_path_approach(direct, candidates).index, 1)

        detour = walker_flood(0, {1, 2, 14})
        self.assertEqual(min_reach_adjacent(2, detour), (2, 13))
        self.assertEqual(min_reach_adjacent(14, detour), (2, 13))
        self.assertEqual(pick_path_approach(detour, candidates).index, 3)

    def test_move_backtracks_full_flood_to_this_turn_endpoint(self) -> None:
        reach = walker_flood(0, {1, 14})
        discovery_rank = rank_map_from_reach(0, reach)
        full_cost, goal = min_reach_adjacent(14, reach)
        self.assertEqual((full_cost, goal), (2, 13))

        # Cell1 is blocked, so the only first step of this shortest route is 12.
        self.assertEqual(reach[12], 1)
        self.assertEqual(
            rank_map_move_endpoint(0, goal, reach, discovery_rank, speed=1), 12
        )
        self.assertEqual(
            rank_map_move_endpoint(0, goal, reach, discovery_rank, speed=2), 13
        )

        restored = speed_limited_reach(reach, speed=1)
        self.assertEqual(restored[12], 1)  # selected endpoint remains shaded
        self.assertEqual(restored[13], 0)  # full-flood tail is hidden this turn

    def test_cautious_enemy_flood_keeps_active_origin_as_open_obstacle(self) -> None:
        # Enemy@0 has speed1, active origin@1, prospective path cell@2.  Keeping
        # active@1 occupied means no neighbor of cell2 is enemy-reachable.  The
        # former UnitRemover behavior incorrectly marked cell1 as reach=1 and
        # therefore treated cell2 as threatened.
        active_kept = walker_flood(0, {1}, max_depth=1)
        active_removed = walker_flood(0, set(), max_depth=1)
        self.assertEqual(active_kept[1], 0)
        self.assertEqual(active_removed[1], 1)
        self.assertFalse(has_reachable_adjacent(2, active_kept))
        self.assertTrue(has_reachable_adjacent(2, active_removed))

    def test_unreachable_enemy_is_skipped_even_with_higher_threat(self) -> None:
        # Corner target0 has exactly three landing neighbors; occupy all three.
        # A second target remains reachable and must win even with tiny threat.
        reach = walker_flood(44, {0, 1, 11, 12, 54})
        self.assertEqual(min_reach_adjacent(0, reach), (0xFF, 0xFF))
        reachable_distance, _goal = min_reach_adjacent(54, reach)
        self.assertNotIn(reachable_distance, (0, 0xFF))

        pick = pick_path_approach(
            reach,
            (
                ApproachCandidate(index=1, cell=0, threat=0xFFFF),
                ApproachCandidate(index=3, cell=54, threat=1),
            ),
        )
        self.assertIsNotNone(pick)
        assert pick is not None
        self.assertEqual(pick.index, 3)

    def test_exact_path_priority_tie_selects_later_enemy(self) -> None:
        reach = walker_flood(49, {47, 51})
        self.assertEqual(min_reach_adjacent(47, reach)[0], 1)
        self.assertEqual(min_reach_adjacent(51, reach)[0], 1)
        pick = pick_path_approach(
            reach,
            (
                ApproachCandidate(index=1, cell=47, threat=77),
                ApproachCandidate(index=3, cell=51, threat=77),
            ),
        )
        self.assertIsNotNone(pick)
        assert pick is not None
        self.assertEqual(pick.index, 3)

    def test_rank_map_endpoints_match_open_bfs_on_every_empty_board_path(self) -> None:
        for origin in range(BOARD_CELLS):
            open_map = open_bfs(origin, set())
            reach = walker_flood(origin, set())
            discovery_rank = rank_map_from_reach(origin, reach)
            self.assertEqual(reach, open_map.reach, f"cost map origin={origin}")
            self.assertEqual(
                discovery_rank,
                open_map.discovery_rank,
                f"discovery order origin={origin}",
            )
            actual_parents = tuple(
                0xFF
                if target == origin or reach[target] == 0
                else rank_map_parent(origin, target, reach, discovery_rank)
                for target in range(BOARD_CELLS)
            )
            self.assertEqual(
                actual_parents,
                open_map.parent,
                f"parent chain origin={origin}",
            )

            for speed in range(3, 10):
                current_reach = speed_limited_reach(reach, speed)
                expected = tuple(
                    open_bfs_move_endpoint(origin, target, open_map, speed)
                    for target in range(BOARD_CELLS)
                )
                actual = tuple(
                    closest_turn_cell(
                        origin,
                        target,
                        reach,
                        current_reach,
                        discovery_rank,
                    )
                    for target in range(BOARD_CELLS)
                )
                self.assertEqual(
                    actual,
                    expected,
                    f"endpoint origin={origin}, speed={speed}",
                )

    def test_rank_map_endpoints_match_open_bfs_with_randomized_blockers(self) -> None:
        rng = random.Random(0x484D4D32)
        for trial in range(256):
            origin = rng.randrange(BOARD_CELLS)
            density = rng.uniform(0.05, 0.45)
            occupied = {
                cell
                for cell in range(BOARD_CELLS)
                if cell != origin and rng.random() < density
            }
            open_map = open_bfs(origin, occupied)
            reach = walker_flood(origin, occupied)
            discovery_rank = rank_map_from_reach(origin, reach)
            self.assertEqual(reach, open_map.reach, f"cost map trial={trial}")
            self.assertEqual(
                discovery_rank,
                open_map.discovery_rank,
                f"discovery order trial={trial}",
            )
            actual_parents = tuple(
                0xFF
                if target == origin or reach[target] == 0
                else rank_map_parent(origin, target, reach, discovery_rank)
                for target in range(BOARD_CELLS)
            )
            self.assertEqual(
                actual_parents,
                open_map.parent,
                f"parent chain trial={trial}",
            )

            for speed in range(3, 10):
                current_reach = speed_limited_reach(reach, speed)
                expected = tuple(
                    open_bfs_move_endpoint(origin, target, open_map, speed)
                    for target in range(BOARD_CELLS)
                    if reach[target] != 0
                )
                actual = tuple(
                    closest_turn_cell(
                        origin,
                        target,
                        reach,
                        current_reach,
                        discovery_rank,
                    )
                    for target in range(BOARD_CELLS)
                    if reach[target] != 0
                )
                self.assertEqual(
                    actual,
                    expected,
                    f"endpoint trial={trial}, speed={speed}",
                )

    def test_rank_map_known_tie_uses_the_open_fifo_parent(self) -> None:
        origin, target, speed = 0, 44, 3
        open_map = open_bfs(origin, set())
        reach = walker_flood(origin, set())
        discovery_rank = rank_map_from_reach(origin, reach)
        self.assertEqual(open_map.reach[target], 4)
        self.assertEqual(open_map.parent[target], 34)
        self.assertEqual(
            rank_map_parent(origin, target, reach, discovery_rank),
            open_map.parent[target],
        )
        self.assertEqual(
            rank_map_move_endpoint(
                origin, target, reach, discovery_rank, speed
            ),
            34,
        )

    def test_melee_full_tie_prefers_nearest_only_within_same_defender(self) -> None:
        attacker = 95
        far = MeleeOutcomeCandidate(51, 39, position_value=300, threat=200)
        near = MeleeOutcomeCandidate(51, 50, position_value=300, threat=200)
        self.assertEqual(battle_hex_distance(attacker, far.cell), 5)
        self.assertEqual(battle_hex_distance(attacker, near.cell), 4)
        self.assertEqual(choose_melee_outcome(attacker, (far, near)), near)

        # Across defenders, Open's outer target order remains stable on a full
        # tie; geometric sorting is local to one defender's attack positions.
        nearer_other_defender = MeleeOutcomeCandidate(
            52, 50, position_value=300, threat=200
        )
        self.assertEqual(
            choose_melee_outcome(attacker, (far, nearer_other_defender)), far
        )

    def test_full_melee_outcome_always_prefers_immediate_over_future(self) -> None:
        future = FullMeleeOutcomeCandidate(
            51, 39, position_value=0xFFFF, threat=0xFFFF, status=1
        )
        immediate = FullMeleeOutcomeCandidate(
            52, 50, position_value=1, threat=1, status=2
        )
        self.assertEqual(
            choose_full_melee_outcome(95, (future, immediate)), immediate
        )
        self.assertEqual(
            choose_full_melee_outcome(95, (immediate, future)), immediate
        )

    def test_exact_cover_attack_uses_threat_and_keeps_first_full_tie(self) -> None:
        low = FullMeleeOutcomeCandidate(
            51, 50, position_value=300, threat=100, status=2
        )
        high = FullMeleeOutcomeCandidate(
            52, 50, position_value=300, threat=200, status=2
        )
        equal_later = FullMeleeOutcomeCandidate(
            53, 50, position_value=300, threat=200, status=2
        )
        self.assertEqual(
            choose_full_melee_outcome(95, (low, high, equal_later)), high
        )

    def test_flying_reach_is_exhaustive_for_all_99_origins_and_landings(self) -> None:
        for origin in range(BOARD_CELLS):
            empty_board = flying_reach(origin, {origin})
            self.assertEqual(empty_board[origin], 0xFF)
            self.assertEqual(empty_board.count(1), BOARD_CELLS - 1)

            for occupied_cell in range(BOARD_CELLS):
                occupied = {origin, occupied_cell}
                reach = flying_reach(origin, occupied)
                with self.subTest(origin=origin, occupied=occupied_cell):
                    expected = tuple(
                        0xFF
                        if cell == origin
                        else 0
                        if cell in occupied
                        else 1
                        for cell in range(BOARD_CELLS)
                    )
                    self.assertEqual(reach, expected)

    def test_flying_defense_is_exempt_from_the_rough_two_turn_gate(self) -> None:
        for speed in range(10):
            for distance in range(99):
                self.assertFalse(
                    defense_rough_gate_rejects(
                        is_flying=True,
                        any_immediate=True,
                        distance=distance,
                        speed=speed,
                    )
                )
                self.assertEqual(
                    defense_rough_gate_rejects(
                        is_flying=False,
                        any_immediate=True,
                        distance=distance,
                        speed=speed,
                    ),
                    distance > speed * 2,
                )
                self.assertFalse(
                    defense_rough_gate_rejects(
                        is_flying=False,
                        any_immediate=False,
                        distance=distance,
                        speed=speed,
                    )
                )

    def test_flying_cautious_path_keeps_every_direct_landing(self) -> None:
        for landing in range(BOARD_CELLS):
            for threat in (0, 1, 0xFFFF):
                self.assertEqual(
                    cautious_path_destination(
                        (landing,), (threat,), is_flying=True
                    ),
                    landing,
                )
        # The ordinary walker rule still picks the farthest step among equal
        # minima, matching Open's forward traversal with <= replacement.
        self.assertEqual(
            cautious_path_destination(
                (12, 13, 14, 15), (5, 2, 7, 2), is_flying=False
            ),
            15,
        )


class ProductionSourceInvariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = ASM_PATH.read_text(encoding="utf-8")
        cls.main_source = MAIN_ASM_PATH.read_text(encoding="utf-8")
        cls.generated_source = GENERATED_PATH.read_text(encoding="utf-8")
        cls.generated_speed_source = GENERATED_SPEED_PATH.read_text(encoding="utf-8")
        cls.pack_source = PACK_PATH.read_text(encoding="utf-8")

    def block(self, label: str, next_label: str) -> list[str]:
        return canonical_lines(source_block(self.source, label, next_label))

    def main_block(self, label: str, next_label: str) -> list[str]:
        return canonical_lines(
            source_block(
                self.main_source,
                label,
                next_label,
                source_path=MAIN_ASM_PATH,
            )
        )

    def test_combat_rng_source_is_the_full_period_lcg(self) -> None:
        lines = self.block("Battle_CombatRand16", "Battle_RollDamage")
        assert_ordered(
            self,
            lines,
            "LD HL, (BattleCombatSeed)",
            "LD D, H",
            "LD E, L",
            "ADD HL, HL",
            "ADD HL, HL",
            "ADD HL, DE",
            "INC HL",
            "LD (BattleCombatSeed), HL",
        )
        self.assertEqual(lines.count("ADDHL,HL"), 2)

    def test_damage_uses_two_clamped_bounds_and_inclusive_roll(self) -> None:
        modifier = self.block("Battle_ApplyDmgMod", "Battle_CalcDamageBound")
        assert_ordered(
            self,
            modifier,
            "CALL Battle_Mul16x8",
            "JP Battle_DivMul24by20",
        )
        self.assertNotIn("LDHL,#FFFF", modifier)

        divide = self.main_block("Battle_DivMul24by20", "Battle_TypeToMonId")
        assert_ordered(
            self,
            divide,
            "LD B, 24",
            "LD A, (BattleMulBuf + 2)",
            "OR A",
            "LD HL, (BattleMulBuf)",
            "RET Z",
            "LD HL, #FFFF",
            "RET",
        )

        bounds = self.block("Battle_CalcDamageBound", "Battle_InitHP")
        assert_ordered(
            self,
            bounds,
            "CALL Battle_CntMulA",
            "CALL Battle_ApplyDmgMod",
            "LD A, (BattleMeleePen)",
            "SRL H",
            "RR L",
            "LD A, H",
            "OR L",
            "RET NZ",
            "INC L",
        )

        attack = self.block("Battle_Attack", "Battle_Retaliate")
        assert_ordered(
            self,
            attack,
            "CALL Battle_CalcDamageBound",
            "LD (BattleAnlN1), HL",
            "CALL Battle_CalcDamageBound",
            "LD (BattleAnlN2), HL",
            "CALL Battle_RollDamage",
        )
        self.assertEqual(attack.count("CALLBATTLE_CALCDAMAGEBOUND"), 2)

        roll = self.block("Battle_RollDamage", "Battle_CalcAnimSlot")
        self.assertGreaterEqual(roll.count("CALLBATTLE_COMBATRAND16"), 4)
        assert_ordered(
            self,
            roll,
            "LD HL, (BattleAnlN2)",
            "LD DE, (BattleAnlN1)",
            "SBC HL, DE",
        )
        self.assertIn("JRC,.RDDRAW", roll)   # narrow rejection
        self.assertIn("JRC,.RDWDRAW", roll)  # wide rejection
        self.assertIn("LDHL,(BATTLEANLN1)", roll)  # singleton interval

    def test_equal_speed_source_preserves_side_and_round_reset(self) -> None:
        enter = self.block("Battle_Enter", "Battle_NextTurn")
        assert_ordered(
            self,
            enter,
            "LD A, #FF",
            "LD (BattleLastSide), A",
        )

        turn = self.block("Battle_NextTurn", "Battle_UnitSpeed")
        assert_ordered(
            self,
            turn,
            "LD A, (BattleLastSide)",
            "INC A",
            "AND 1",
            "LD (BattleSideTmp), A",
            "LD D, (HL)",
            "PUSH DE",
            "LD D, 0",
            "POP DE",
            "CP D",
            "LD A, D",
            "LD (BattleAliveCnt), A",
            "LD A, (BattleAliveCnt)",
            "LD (BattleLastSide), A",
        )
        assert_ordered(
            self,
            turn,
            "LD HL, BattleActed",
            "LD B, BATTLE_UNIT_COUNT * 2",
            "LD (HL), 0",
            "JP .retry",
        )

    def test_end_is_checked_before_next_turn_and_no_forced_winner_exists(self) -> None:
        end_turn = self.block("Battle_EndTurn", "Battle_ApplySpeed")
        assert_ordered(
            self,
            end_turn,
            "CALL Battle_CheckEnd",
            "LD A, (BattleResult)",
            "OR A",
            "RET NZ",
            "JP Battle_NextTurn",
        )

        production_code = code_without_comments(self.source)
        self.assertNotRegex(production_code, r"(?i)\bBattle_AIForceEnd\b")

    def test_50_round_no_death_limit_resets_decrements_and_hands_back_side0(self) -> None:
        all_code = canonical_lines(code_without_comments(self.source))
        self.assertIn("BATTLENODEATHLEFTEQUBATTLEWINTEXTBUF+4", all_code)
        self.assertIn("BATTLEDEATHTHISROUNDEQUBATTLEWINTEXTBUF+5", all_code)
        self.assertIn("BATTLENODEATHROUNDEQUBATTLEWINTEXTBUF+6", all_code)

        enter = self.block("Battle_Enter", "Battle_NextTurn")
        assert_ordered(
            self,
            enter,
            "XOR A",
            "LD (BattleDeathThisRound), A",
            "LD (BattleNoDeathRound), A",
            f"LD A, {MAX_TURNS_WITHOUT_DEATHS}",
            "LD (BattleNoDeathLeft), A",
        )

        update_text = source_block(self.source, "Battle_Update", "Battle_MoveActive")
        update = canonical_lines(update_text)
        assert_ordered(
            self,
            update,
            "CP BATTLE_STATUS_BUTTON_BASE",
            "JR C, .inputret",
            "LD A, (BattleStatusMsg)",
            "CP C",
            "JR NZ, .inputret",
            "LD A, C",
            "CP BATTLE_STATUS_BUTTON_BASE + 1",
            "JP C, .autoon",
        )
        auto_start = update_text.index(".autoon:")
        auto_end = update_text.index(".setopen:", auto_start)
        auto_branch = canonical_lines(update_text[auto_start:auto_end])
        assert_ordered(
            self,
            auto_branch,
            "XOR A",
            "LD (BattleDeathThisRound), A",
            "LD (BattleNoDeathRound), A",
            "INC A",
            "LD (BattleAutoMode), A",
        )
        self.assertNotIn("LD(BATTLENODEATHLEFT),A", auto_branch)

        event = self.block("Battle_SetEvent", "Battle_EvtAtkAddr")
        assert_ordered(
            self,
            event,
            "LD (BattleEvtKill), HL",
            "LD A, H",
            "OR L",
            "JR Z, .nokill",
            "LD A, 1",
            "LD (BattleDeathThisRound), A",
        )

        # The guard deliberately does not live in round scheduling: it runs
        # only after AIControlsActive has granted an actual planner turn.
        new_round = self.block("Battle_NextTurn", "Battle_UnitSpeed")
        self.assertNotIn("CALLBATTLE_CHECKNODEATHAUTO", new_round)
        self.assertFalse(any("BATTLENODEATH" in line for line in new_round))
        self.assertFalse(any("BATTLEDEATHTHISROUND" in line for line in new_round))

        helper = self.main_block("Battle_CheckNoDeathAuto", "CoreEnd")
        assert_ordered(
            self,
            helper,
            "LD A, (BattleActiveUnit)",
            "CALL Battle_UnitAddr",
            "INC HL",
            "INC HL",
            "LD A, (HL)",
            "OR A",
            "JR NZ, .keep",
            "LD A, (BattleNoDeathLeft)",
            "OR A",
            "JR Z, .autooff",
            "LD A, (BattleRound)",
            "LD B, A",
            "LD A, (BattleNoDeathRound)",
            "OR A",
            "JR Z, .reset",
            "CP B",
            "JR Z, .keep",
            "INC A",
            "CP B",
            "JR NZ, .reset",
            "LD A, (BattleDeathThisRound)",
            "OR A",
            "JR NZ, .reset",
            "LD A, (BattleNoDeathLeft)",
            "DEC A",
            f"LD A, {MAX_TURNS_WITHOUT_DEATHS}",
            "LD (BattleNoDeathLeft), A",
            "LD A, B",
            "LD (BattleNoDeathRound), A",
            "XOR A",
            "LD (BattleDeathThisRound), A",
            "LD A, (BattleNoDeathLeft)",
            "OR A",
            "JR NZ, .keep",
            "LD (BattleAutoMode), A",
            "RET",
            "LD A, 1",
            "RET",
        )

        maybe_act = self.block("Battle_AIMaybeAct", "Battle_AITurn")
        assert_ordered(
            self,
            maybe_act,
            "CALL Battle_AIControlsActive",
            "OR A",
            "RET Z",
            "CALL Battle_CheckNoDeathAuto",
            "OR A",
            "RET Z",
            "LD A, (FrameCounter)",
        )
        self.assertNotIn("CALLBATTLE_ENDTURN", maybe_act)
        self.assertNotIn("JPBATTLE_NEXTTURN", maybe_act)

    def test_four_type_generator_and_generated_tables_stay_aligned(self) -> None:
        self.assertEqual(
            python_literal_assignment(self.pack_source, "UNIT_TYPES"),
            [
                ("PEASANT.ICN", 1),
                ("ARCHER.ICN", 1),
                ("SPRITE.ICN", 1),
                ("DWARF.ICN", 1),
            ],
        )
        self.assertEqual(
            python_literal_assignment(self.pack_source, "UNIT_MONID"),
            [1, 2, 21, 22],
        )
        self.assertEqual(
            python_literal_assignment(self.pack_source, "UNIT_STATE"),
            [(0, 22, 0, 40), (1, 33, 0, 4), (2, 32, 1, 15), (3, 43, 1, 8)],
        )

        # Every baked grammatical form must exist before the generated byte
        # tables are counted: plural/singular attack, perish and move names,
        # plus plural Shoot headings for all four roster types.
        expected_texts = (
            "Peasants do ", "Peasant does ",
            "Archers do ", "Archer does ",
            "Sprites do ", "Sprite does ",
            "Dwarves do ", "Dwarf does ",
            " Peasants perish.", " Peasant perishes.",
            " Archers perish.", " Archer perishes.",
            " Sprites perish.", " Sprite perishes.",
            " Dwarves perish.", " Dwarf perishes.",
            "Peasants", "Peasant", "Archers", "Archer",
            "Sprites", "Sprite", "Dwarves", "Dwarf",
            "Shoot Peasants (", "Shoot Archers (",
            "Shoot Sprites (", "Shoot Dwarves (",
            "Move ", "Fly ", "Attack ", "View ",
        )
        pack_strings = {
            node.value
            for node in ast.walk(ast.parse(self.pack_source))
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        for text_value in expected_texts:
            with self.subTest(text=text_value):
                self.assertIn(text_value, pack_strings)

        self.assertRegex(
            self.generated_source,
            r"(?m)^BATTLE_UNIT_COUNT\s+EQU\s+4\s*$",
        )
        self.assertEqual(
            asm_data_value_count(
                self.generated_speed_source, "GDBattleEvtAtkTab", "GDBattleEvtDmgSfx"
            ),
            4 * 2 * 5,
        )
        self.assertEqual(
            asm_data_value_count(
                self.generated_speed_source, "GDBattleEvtPerishTab", "GDBattleEvtDigitTab"
            ),
            4 * 2 * 5,
        )
        self.assertEqual(
            asm_data_value_count(
                self.generated_speed_source, "GDBattleEvtMoveNameTab", "GDBattleEvtMoveFrom"
            ),
            4 * 2 * 5,
        )
        self.assertEqual(
            asm_data_value_count(
                self.generated_speed_source, "GDBattleShootHeadTab", "GDBattleShootTailPl"
            ),
            4 * 5,
        )
        self.assertEqual(
            asm_data_value_count(
                self.generated_speed_source, "GDBattleStatusHeadTab", "GDBattleStatusHere"
            ),
            4 * 5,
        )
        self.assertEqual(
            asm_data_value_count(
                self.generated_speed_source, "GDBattleCasualtyIconTab", "GDBattleCasualtyOfsTab"
            ),
            4 * 5,
        )

        init_start = self.generated_source.index("BattleUnitStateInit:")
        init_end = self.generated_source.index("BATTLE_RAMG_BASE", init_start)
        init = canonical_lines(self.generated_source[init_start:init_end])
        assert_ordered(
            self,
            init,
            "DEFB 0, 22, 0", "DEFW 40",
            "DEFB 1, 33, 0", "DEFW 4",
            "DEFB 2, 32, 1", "DEFW 15",
            "DEFB 3, 43, 1", "DEFW 8",
        )

        mapping = self.main_block("Battle_TypeToMonId", "Battle_Entry5Addr")
        assert_ordered(
            self,
            mapping,
            "CP 2",
            "JR NC, .sorc",
            "INC A",
            "RET",
            "ADD A, 19",
            "RET",
        )

    def test_four_type_event_and_status_runtime_indexing_is_bounded(self) -> None:
        variants = self.block("Battle_UnitNameVar", "Battle_SetEvent")
        assert_ordered(
            self,
            variants,
            "CALL Battle_UnitAddr",
            "LD A, (HL)",
            "ADD A, A",
            "LD C, A",
            "LD E, (HL)",
            "LD D, (HL)",
            "LD A, D",
            "OR A",
            "LD A, C",
            "RET NZ",
            "DEC E",
            "RET NZ",
            "INC A",
            "RET",
        )

        event_addr = self.block("Battle_EvtAtkAddr", "Battle_EvtEntW")
        assert_ordered(
            self,
            event_addr,
            "LD DE, BattleEvtAtkTab",
            "JP Battle_Entry5Addr",
            "LD DE, BattleEvtPerishTab",
            "JP Battle_Entry5Addr",
        )

        all_code = canonical_lines(code_without_comments(self.source))
        for constant, value in (
            ("BATTLE_STATUS_MOVE_BASE", 1),
            ("BATTLE_STATUS_ATTACK_BASE", 5),
            ("BATTLE_STATUS_SHOOT_BASE", 9),
            ("BATTLE_STATUS_VIEW_BASE", 13),
            ("BATTLE_STATUS_BUTTON_BASE", 17),
        ):
            self.assertIn(f"{constant}EQU{value}", all_code)

        status = self.block("Battle_ComputeStatus", "Battle_StatusButtons")
        self.assertIn("ADDA,BATTLE_STATUS_MOVE_BASE", status)
        self.assertIn("ADDA,BATTLE_STATUS_ATTACK_BASE", status)
        self.assertIn("ADDA,BATTLE_STATUS_SHOOT_BASE", status)
        self.assertEqual(status.count("ADDA,BATTLE_STATUS_VIEW_BASE"), 2)

        field = self.block("Battle_RenderFieldStatus", "Battle_MoveNameAddr")
        assert_ordered(
            self,
            field,
            "DEC A",
            "AND 3",
            "LD (BattleStatusIdx), A",
            "RRCA",
            "RRCA",
            "AND 3",
            "LD (BattleShootN), A",
            "LD A, (BattleStatusIdx)",
            "CP 2",
            "LD A, 0",
            "JR NZ, .fshavehead",
            "INC A",
            "LD (BattleShootT), A",
        )
        self.assertIn("CALLBATTLE_UNITNAMEVAR", field)
        self.assertIn("CALLBATTLE_TYPENAMEADDR", field)

    def test_four_type_casualties_use_four_independent_words_and_icons(self) -> None:
        all_code = canonical_lines(code_without_comments(self.source))
        self.assertIn("BATTLECASKILLSEQUBATTLEWINTEXTBUF", all_code)

        count = self.block("Battle_CountKilled", "Battle_CasKillAddr")
        assert_ordered(
            self,
            count,
            "LD HL, BattleCasKills",
            "LD B, BATTLE_UNIT_COUNT * 2",
            "LD (HL), A",
            "LD B, BATTLE_UNIT_COUNT",
            "LD A, (IX+0)",
            "CALL Battle_CasKillAddr",
            "ADD HL, DE",
            "LD (HL), E",
            "LD (HL), D",
            "DJNZ .ckl",
        )

        address = self.block("Battle_CasKillAddr", "Battle_CasKillValue")
        assert_ordered(
            self,
            address,
            "ADD A, A",
            "LD L, A",
            "LD H, 0",
            "LD DE, BattleCasKills",
            "ADD HL, DE",
            "RET",
        )

        draw = self.block("Battle_DrawCasualtyBlock", "Battle_CasTypeW")
        self.assertIn("LDB,BATTLE_UNIT_COUNT", draw)
        self.assertIn("LDA,BATTLE_UNIT_COUNT-1", draw)
        self.assertIn("JPP,.CASRTL", draw)
        self.assertIn("LDHL,GDBATTLECASUALTYCENTERINDEXTAB", draw)
        self.assertIn("LDHL,GDBATTLECASUALTYCENTERTAB", draw)
        self.assertIn("CALLBATTLE_CASKILLVALUE", draw)

    def test_sparse_archer_mask_loop_stores_index_before_testing_mask(self) -> None:
        picker_text = source_block(
            self.source, "Battle_AIArcMeleePick", "Battle_AIArcherTurn"
        )
        loop_start = picker_text.index(".mpLoop:")
        bit_start = picker_text.index(".mpBit:", loop_start)
        loop_prefix = canonical_lines(picker_text[loop_start:bit_start])
        self.assertEqual(
            loop_prefix[:5],
            [
                "LDA,C",
                "LD(BATTLEARCEIDX),A",
                "LDA,(BATTLEARCADJMASK)",
                "LDB,C",
                "INCB",
            ],
        )

        picker = canonical_lines(picker_text)
        self.assertEqual(picker.count("LD(BATTLEARCEIDX),A"), 1)
        next_start = picker_text.index(".mpNext:")
        next_end = picker_text.index("LD   A, (BattleArcBestE)", next_start)
        next_lines = canonical_lines(picker_text[next_start:next_end])
        assert_ordered(
            self,
            next_lines,
            "LD A, (BattleArcEIdx)",
            "LD C, A",
            "INC C",
            "LD A, C",
            "CP BATTLE_UNIT_COUNT",
            "JP C, .mpLoop",
        )

        self.assertRegex(picker_text, r"ASSERT\s+\{B\s+\.mpLoop\}\s*==\s*#79")
        self.assertRegex(picker_text, r"ASSERT\s+\{B\s+\.mpLoop\s*\+\s*1\}\s*==\s*#32")
        self.assertRegex(
            picker_text,
            r"ASSERT\s+\{\.mpLoop\s*\+\s*2\}\s*==\s*BattleArcEIdx",
        )
        self.assertRegex(
            picker_text,
            r"ASSERT\s+BATTLE_UNIT_COUNT\s*<=\s*8",
        )

    def test_approach_extends_flood_and_uses_real_path_cost(self) -> None:
        reach_text = source_block(
            self.source, "Battle_ComputeReachEx", "Battle_ComputeStatus"
        )
        extend_start = reach_text.index(".crextend:")
        walk_start = reach_text.index(".crwalk:", extend_start)
        extend = canonical_lines(reach_text[extend_start:walk_start])
        assert_ordered(
            self,
            extend,
            "LD HL, BattleReachSpd",
            "LD A, (HL)",
            "INC A",
            "LD (HL), 98",
            "JR .crpass",
        )

        approach = self.block("Battle_AIPickApproach", "Battle_ThreatCacheGet")
        assert_ordered(
            self,
            approach,
            "CALL Battle_ComputeReachEx.crextend",
            "LD A, (BattleThrECell)",
            "CALL Battle_MinReachAdj",
            "CP #FF",
            "JR Z, .apnext",
            "OR A",
            "JR Z, .apnext",
            "LD (BattleApprCurDist), A",
            "LD HL, (BattleApprCurThr)",
            "LD A, (BattleApprBestDist)",
            "CALL Battle_Mul16x8",
            "LD HL, (BattleApprBestThr)",
            "LD A, (BattleApprCurDist)",
            "CALL Battle_Mul16x8",
        )
        self.assertNotIn("CALLBATTLE_GETDISTANCE", approach)
        self.assertGreaterEqual(approach.count("JRZ,.APTAKE"), 2)

    def test_min_reach_adj_returns_cell_and_keeps_first_equal_landing(self) -> None:
        minimum = self.block("Battle_MinReachAdj", "Battle_BuildReachRanks")
        assert_ordered(
            self,
            minimum,
            "CALL Battle_AdjAddr",
            "LD C, #FF",
            "LD D, #FF",
            "LD B, 6",
            "LD E, A",
            "LD BC, BattleReach",
            "LD A, (HL)",
            "OR A",
            "JR Z, .mranext",
            "CP #FF",
            "JR NZ, .mrad",
            "XOR A",
            "CP C",
            "JR NC, .mranext",
            "LD C, A",
            "LD D, E",
            "LD A, C",
            "RET",
        )
        # This routine chooses the free landing beside an enemy. Parent-chain
        # reconstruction is separately and exactly handled by ReachParent.
        self.assertEqual(minimum.count("JRNC,.MRANEXT"), 1)

    def test_reach_rank_map_recreates_open_fifo_order_and_exact_parent(self) -> None:
        ranks = self.block("Battle_BuildReachRanks", "BattlePathDirOrder")
        assert_ordered(
            self,
            ranks,
            "LD HL, BattleReachEn",
            "LD B, 99",
            "XOR A",
            "LD A, (BattleActiveUnit)",
            "CALL Battle_UnitAddr",
            "LD HL, BattleReachEn",
            "LD (HL), 1",
            "LD DE, #0101",
            "LD HL, BattleReachEn",
            "CP E",
            "CALL Battle_AdjAddr",
            "LD HL, BattlePathDirOrder",
            "LD HL, BattleReach",
            "OR A",
            "JR Z, .brnext",
            "LD HL, BattleReachEn",
            "OR A",
            "JR NZ, .brnext",
            "INC D",
            "LD (HL), D",
            "INC E",
            "LD A, D",
            "CP E",
            "JR NC, .brrank",
        )
        rank_order = self.block("BattlePathDirOrder", "Battle_AIMeleeDefense")
        self.assertIn("DEFB0,1,3,5,4,2", rank_order)

        parent = self.main_block("Battle_ReachParent", "Battle_ClosestTurnCell")
        assert_ordered(
            self,
            parent,
            "CALL Battle_AdjAddr",
            "LD C, #FF",
            "LD D, #FF",
            "LD B, 6",
            "LD E, A",
            "LD HL, BattleReachEn",
            "LD A, (HL)",
            "OR A",
            "JR Z, .rpnext",
            "CP C",
            "JR NC, .rpnext",
            "LD C, A",
            "LD D, E",
            "LD A, C",
            "DEC A",
            "LD A, D",
            "RET",
        )
        self.assertNotIn("CALLBATTLE_MINREACHADJ", parent)

        closest = self.main_block("Battle_ClosestTurnCell", "Battle_DefFullOutcome")
        assert_ordered(
            self,
            closest,
            "LD C, A",
            "LD HL, BattleReach",
            "CALL Battle_IdxByte",
            "LD A, (HL)",
            "OR A",
            "LD A, C",
            "RET NZ",
            "CALL Battle_ReachParent",
            "LD C, A",
            "JR .ctloop",
        )

        full_outcome = self.main_block(
            "Battle_DefFullOutcome", "Battle_CellRowCol"
        )
        assert_ordered(
            self,
            full_outcome,
            "CALL Battle_ComputeReachEx.crextend",
            "LD A, 1",
            "LD (BattleMBOFull), A",
            "CALL Battle_AIMeleeBestOutcome",
            "CALL Battle_ComputeReachable",
            "LD A, (BattleMBOFound)",
            "OR A",
            "RET Z",
            "CP 2",
            "RET Z",
            "LD A, (BattleMoveDestCell)",
            "CALL Battle_ClosestTurnCell",
            "LD (BattleMoveDestCell), A",
            "LD A, 1",
            "RET",
        )

        row_column = self.main_block("Battle_CellRowCol", "CoreEnd")
        assert_ordered(
            self,
            row_column,
            "LD B, 0",
            "CP 11",
            "JR C, .rcdone",
            "SUB 11",
            "INC B",
            "JR .rcloop",
            "RET",
        )

    def test_move_toward_backtracks_and_has_unreachable_stay_fallback(self) -> None:
        move = self.block("Battle_AIMoveToward", "Battle_AICautiousStop")
        assert_ordered(
            self,
            move,
            "CALL Battle_ComputeReachEx.crextend",
            "CALL Battle_BuildReachRanks",
            "LD A, (BattleTargetUnit)",
            "CALL Battle_UnitAddr",
            "CALL Battle_MinReachAdj",
            "CP #FF",
            "JR Z, .mtstay",
            "LD A, D",
            "LD (BattleMoveDestCell), A",
            "CALL Battle_ComputeReachable",
            "LD A, (BattleMoveDestCell)",
            "CALL Battle_ClosestTurnCell",
            "LD (BattleMoveDestCell), A",
            "RET",
            "LD A, (BattleActiveUnit)",
            "CALL Battle_UnitAddr",
            "LD A, (HL)",
            "LD (BattleMoveDestCell), A",
            "JP Battle_ComputeReachable",
        )
        self.assertEqual(move[-1], "JPBATTLE_COMPUTEREACHABLE")

    def test_full_mbo_and_defense_restore_current_turn_reach(self) -> None:
        mbo = self.block("Battle_AIMeleeBestOutcome", "Battle_MinReachAdj")
        assert_ordered(
            self,
            mbo,
            "LD A, (BattleMBOFull)",
            "CP 2",
            "JR NZ, .mbocellok",
            "LD A, (BattleDefBestCover)",
            "LD HL, BattleMBOCurCell",
            "CP (HL)",
            "JP NZ, .mboKpop",
            "LD A, 2",
            "LD (BattleMBOCurImm), A",
            "LD A, (BattleMBOFull)",
            "LD A, (HL)",
            "CP #FF",
            "LD HL, BattleDefActSpd",
            "CP (HL)",
            "JR C, .mboreachok",
            "JR Z, .mboreachok",
            "LD A, 1",
            "LD (BattleMBOCurImm), A",
            "LD A, (BattleMBOFound)",
            "LD HL, BattleMBOCurImm",
            "CP (HL)",
            "JR C, .mbotake",
            "JR NZ, .mboKpop",
            "LD A, (BattleMBOCurImm)",
            "LD (BattleMBOFound), A",
            "LD (BattleMBOFull), A",
            "LD A, (BattleMBOFound)",
            "RET",
        )

        defense = self.block("Battle_AIMeleeDefense", "Battle_UnitHandFighting")
        assert_ordered(
            self,
            defense,
            "CALL Battle_AIMeleeBestOutcome",
            "LD (BattleDefAnyImm), A",
            "CALL Battle_ComputeReachEx.crextend",
            "CALL Battle_BuildReachRanks",
            "LD A, (BattleActiveUnit)",
            "CALL Battle_UnitAddr",
            "LD A, (HL)",
            "CP 2",
            "JR NZ, .dfstats",
            "XOR A",
            "LD (BattleDefAnyImm), A",
            "LD A, (HL)",
            "CALL Battle_TypeToMonId",
            "CALL Battle_MinReachAdj",
            "CALL Battle_ComputeReachable",
            "LD A, (BattleDefBestMask)",
            "LD (BattleMBOEnMask), A",
            "CALL Battle_DefFullOutcome",
            "OR A",
            "JR Z, .dfGoCover",
            "LD A, (BattleActiveUnit)",
            "CALL Battle_UnitAddr",
            "LD A, (HL)",
            "CP 2",
            "LD A, (BattleDefBestCover)",
            "LD HL, BattleReach",
            "CALL Battle_IdxByte",
            "LD A, (HL)",
            "OR A",
            "JR Z, .dfCoverMove",
            "LD A, 2",
            "LD (BattleMBOFull), A",
            "CALL Battle_AIMeleeBestOutcome",
            "OR A",
            "RET NZ",
            "LD A, (BattleDefBestCover)",
            "CALL Battle_ClosestTurnCell",
            "LD (BattleMoveDestCell), A",
            "LD A, 1",
            "LD (BattleMBOZoneOnly), A",
            "CALL Battle_DefFullOutcome",
            "OR A",
            "JR Z, .dfSkip",
            "RET",
        )
        self.assertEqual(defense.count("CALLBATTLE_COMPUTEREACHABLE"), 1)
        self.assertEqual(defense.count("CALLBATTLE_DEFFULLOUTCOME"), 2)
        # Open accepts equal archerValue and therefore replaces with the later
        # friendly stack. Only the value<best branch may skip the candidate.
        value_tail = source_block(
            self.source, "Battle_AIMeleeDefense", "Battle_UnitHandFighting"
        ).split("SBC  HL, DE", 1)[1].split(".dfTake:", 1)[0]
        self.assertIn("JR   C, .dfFnext", value_tail)
        self.assertNotIn("JR   Z, .dfFnext", value_tail)

    def test_cautious_enemy_flood_does_not_remove_active_origin(self) -> None:
        cautious_text = source_block(
            self.source, "Battle_AICautiousStop", "Battle_CellAdjReachEn"
        )
        flood_start = cautious_text.index(
            "LD   A, (BattleCautEIdx)             ; флуд за врага"
        )
        call_start = cautious_text.index("CALL Battle_ComputeReachEx", flood_start)
        flood_end = cautious_text.index("\n", call_start)
        enemy_flood = canonical_lines(cautious_text[flood_start:flood_end])
        cautious = canonical_lines(cautious_text)
        assert_ordered(
            self,
            cautious,
            "LD A, (BattleActiveUnit)",
            "CALL Battle_UnitAddr",
            "LD A, (HL)",
            "CP 2",
            "RET Z",
            "INC HL",
            "LD A, (HL)",
            "LD HL, BattleMoveDestCell",
            "CP (HL)",
            "RET Z",
            "LD A, (HL)",
            "LD C, A",
            "CALL Battle_ReachParent",
            "JR NZ, .csrec",
            "LD HL, BattleCautThr",
            "LD A, (BattleCautEIdx)",
            "LD HL, BattleReachEn",
            "LD (BattleReachBufPtr), HL",
            "CALL Battle_ComputeReachEx",
        )
        assert_ordered(
            self,
            enemy_flood,
            "LD A, (BattleCautEIdx)",
            "LD (BattleReachUnit), A",
            "LD HL, BattleReachEn",
            "LD (BattleReachBufPtr), HL",
            "LD A, #FF",
            "LD (BattleFindIgnore), A",
            "CALL Battle_ComputeReachEx",
        )
        self.assertNotIn("LDA,(BATTLEACTIVEUNIT)", enemy_flood)

    def test_melee_exact_tie_checks_nearest_only_for_same_defender(self) -> None:
        outcome = self.block("Battle_AIMeleeBestOutcome", "Battle_MinReachAdj")
        assert_ordered(
            self,
            outcome,
            "LD HL, (BattleMBOCurPV)",
            "LD DE, (BattleMBOPV)",
            "SBC HL, DE",
            "JR Z, .mbopveq",
            "LD HL, (BattleMBOCurThr)",
            "LD DE, (BattleMBOThr)",
            "SBC HL, DE",
            "JR C, .mboKpop",
            "JR Z, .mbotie",
            "LD A, (BattleMBOTgt)",
            "LD HL, BattleMBOEIdx",
            "CP (HL)",
            "JR NZ, .mboKpop",
            "LD A, (BattleMBOCurCell)",
            "LD E, A",
            "CALL Battle_GetDistance",
            "PUSH AF",
            "LD A, (BattleMBOCell)",
            "LD E, A",
            "CALL Battle_GetDistance",
            "POP BC",
            "CP B",
            "JR C, .mboKpop",
            "JR Z, .mboKpop",
        )
        self.assertEqual(outcome.count("CALLBATTLE_GETDISTANCE"), 2)

    def test_human_move_requires_a_reachable_non_origin_cell(self) -> None:
        move = self.block("Battle_MoveActive", "Battle_UnitAddr")
        assert_ordered(
            self,
            move,
            "LD A, (BattleHoverCell)",
            "CP 99",
            "RET NC",
            "LD HL, BattleReach",
            "ADD HL, DE",
            "LD A, (HL)",
            "OR A",
            "RET Z",
            "INC A",
            "RET Z",
            "LD (BattleMoveDestCell), A",
            "JP Battle_StartMove",
        )

    def test_sprite_flight_reaches_every_free_landing_at_cost_one(self) -> None:
        reach_text = source_block(self.source, "Battle_ComputeReachEx", "Battle_ComputeStatus")
        fly_start = reach_text.index(".crfly:")
        fly_end = reach_text.index(".crwalk:", fly_start)
        reach = canonical_lines(reach_text[:fly_end])
        fly = canonical_lines(reach_text[fly_start:fly_end])
        assert_ordered(
            self,
            reach,
            "CALL Battle_UnitAddr",
            "LD A, (HL)",
            "CP 2",
            "JR NZ, .crwalk",
            "CALL Battle_FindUnitAtCell",
            "CP #FF",
            "JR NZ, .crfnext",
            "LD A, (BattleRshCell)",
            "LD (HL), 1",
            "CP 99",
            "JR C, .crfly",
        )
        self.assertNotIn("CALLBATTLE_GETDISTANCE", fly)
        self.assertNotIn("LDA,(BATTLEREACHSPD)", fly)

    def test_sprite_attack_has_no_enemy_retaliation(self) -> None:
        retaliate = self.block("Battle_Retaliate", "Battle_SetEvent")
        assert_ordered(
            self,
            retaliate,
            "LD A, (BattleWasMelee)",
            "OR A",
            "RET Z",
            "LD A, (BattleActiveUnit)",
            "CALL Battle_UnitAddr",
            "LD A, (HL)",
            "CP 2",
            "RET Z",
            "LD A, (BattleTargetUnit)",
        )

    def test_any_live_enemy_sprite_blocks_archer_retreat(self) -> None:
        archer = self.block("Battle_AIArcherTurn", "Battle_AIActiveIsArcher")
        assert_ordered(
            self,
            archer,
            "LD C, 0",
            "LD A, C",
            "LD HL, BattleEnemyCache",
            "CALL Battle_IdxByte",
            "LD A, (HL)",
            "OR A",
            "JR Z, .arcflyn",
            "LD A, C",
            "CALL Battle_UnitAddr",
            "LD A, (HL)",
            "CP 2",
            "JP Z, .arcHand",
        )


if __name__ == "__main__":
    print("Pure-Python battle regression; NOT a Z80 emulator or Unreal proof run.")
    unittest.main(verbosity=2)
