#!/usr/bin/env python3
"""Static OpenHMM2 battle-UI contract regression.

This test reads the checked-in OpenHMM2 source and original HEROES2.AGG, then
checks the battle packer, generated tables and Z80 source against that local
reference.  It never starts Unreal and never emulates the Z80.

Run from any directory:

    python Source/Tools/test_battle_ui_reference.py

Some tests intentionally fail while the production battle UI is incomplete.
Every failure names the missing source contract instead of accepting a static
sprite or a silent fallback as an animation.
"""

from __future__ import annotations

import ast
import importlib.util
import math
from pathlib import Path
import re
import struct
import sys
import unittest


SOURCE_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SOURCE_ROOT.parent
OPEN_ROOT = PROJECT_ROOT.parent / "OpenHMM2"

PACK_PATH = Path(__file__).resolve().with_name("battle_pack.py")
BATTLE_ASM_PATH = SOURCE_ROOT / "ASM" / "battle.asm"
GENERATED_PATH = SOURCE_ROOT / "ASM" / "generated_battle.inc"
GENERATED_SPEED_PATH = SOURCE_ROOT / "ASM" / "generated_battle_speed.inc"
GENERATED_OBJECTS_PATH = SOURCE_ROOT / "ASM" / "generated_objects.inc"
VIEWPORT_PACK_PATH = Path(__file__).resolve().with_name("viewport_pack.py")

OPEN_INTERFACE_PATH = OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_interface.cpp"
OPEN_INTERFACE_H_PATH = OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_interface.h"
OPEN_CELL_PATH = OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_cell.cpp"
OPEN_BOARD_PATH = OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_board.cpp"
OPEN_ANIMATION_PATH = OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_animation.cpp"
OPEN_ACTION_PATH = OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_action.cpp"
OPEN_DIALOGS_PATH = OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_dialogs.cpp"
OPEN_BIN_INFO_PATH = OPEN_ROOT / "src" / "fheroes2" / "agg" / "bin_info.cpp"
OPEN_ICN_PATH = OPEN_ROOT / "src" / "fheroes2" / "agg" / "icn.cpp"
OPEN_DELAYS_PATH = OPEN_ROOT / "src" / "fheroes2" / "game" / "game_delays.cpp"
OPEN_MATH_PATH = OPEN_ROOT / "src" / "engine" / "math_tools.cpp"
OPEN_TOOLS_PATH = OPEN_ROOT / "src" / "engine" / "tools.cpp"
OPEN_LOCALEVENT_PATH = OPEN_ROOT / "src" / "engine" / "localevent.cpp"
OPEN_LOCALEVENT_H_PATH = OPEN_ROOT / "src" / "engine" / "localevent.h"


# The order is free in production, but every entry must have a generated group
# column. WINCE in the user-visible contract is Open's WINCE_UP + WINCE_END.
FULL_ANIMATION_GROUPS = (
    "STATIC",
    "IDLE1",
    "IDLE2",
    "IDLE3",
    "MOVE_MAIN",
    "ATTACK1",
    "ATTACK1_END",
    "ATTACK2",
    "ATTACK2_END",
    "ATTACK3",
    "ATTACK3_END",
    "SHOOT1",
    "SHOOT1_END",
    "SHOOT2",
    "SHOOT2_END",
    "SHOOT3",
    "SHOOT3_END",
    "WINCE_UP",
    "WINCE_END",
    "DEATH",
)

# These are engine animation states rather than extra FRM BIN columns. OpenHMM2
# derives them from the original movement groups for flyers.
DERIVED_ANIMATION_GROUPS = {
    2: {
        "FLY_UP": ("MOVE_START",),
        "FLY_LAND": ("MOVE_STOP", "STATIC"),
    }
}

BIN_ANIMATION_NAMES = (
    "MOVE_START",
    "MOVE_TILE_START",
    "MOVE_MAIN",
    "MOVE_TILE_END",
    "MOVE_STOP",
    "MOVE_ONE",
    "TEMPORARY",
    "STATIC",
    "IDLE1",
    "IDLE2",
    "IDLE3",
    "IDLE4",
    "IDLE5",
    "DEATH",
    "WINCE_UP",
    "WINCE_END",
    "ATTACK1",
    "ATTACK1_END",
    "DOUBLEHEX1",
    "DOUBLEHEX1_END",
    "ATTACK2",
    "ATTACK2_END",
    "DOUBLEHEX2",
    "DOUBLEHEX2_END",
    "ATTACK3",
    "ATTACK3_END",
    "DOUBLEHEX3",
    "DOUBLEHEX3_END",
    "SHOOT1",
    "SHOOT1_END",
    "SHOOT2",
    "SHOOT2_END",
    "SHOOT3",
    "SHOOT3_END",
)

UNIT_BIN_NAMES = ("PEAS_FRM.BIN", "ARCHRFRM.BIN", "SPRITFRM.BIN", "DWARFFRM.BIN")
UNIT_NAMES = ("Peasant", "Archer", "Sprite", "Dwarf")

EXPECTED_PANEL = (
    (4, 0, 443),    # Auto released
    (6, 0, 461),    # Settings released
    (8, 49, 443),   # upper status
    (9, 49, 463),   # lower status
    (0, 591, 443),  # Skip released
)

EXPECTED_PANEL_RECTS = {
    "auto": (0, 443, 49, 461),
    "settings": (0, 461, 49, 480),
    "status_top": (49, 443, 592, 463),
    "status_bottom": (49, 463, 592, 480),
    "skip": (591, 443, 640, 480),
}

EXPECTED_PANEL_PRESSED = (
    (5, 0, 443),    # Auto pressed
    (7, 0, 461),    # Settings pressed
    (1, 591, 443),  # Skip pressed
)

# DialogBattleSummary's result sequences. Frame 0 is the base restored when a
# sequence starts; the visible animation frames are the inclusive ranges below.
# The compact (ICN, first, last, loop) form is also the required auditable
# production manifest used by the packer.
EXPECTED_RESULT_ANIMATION_SEQUENCES = {
    1: (("WINCMBT.ICN", 1, 20, True),),
    2: (
        ("CMBTLOS1.ICN", 1, 30, False),
        ("CMBTLOS2.ICN", 1, 29, False),
        ("CMBTLOS3.ICN", 1, 22, True),
    ),
}
RESULT_ANIMATION_DELAY_MS = 75

# Cell::GetTriangleDirection uses these eight points around the cell centre.
# Notice that the top and bottom tips of the rendered 44x52 hexagon are not in
# the hit polygon: the hit shape is the exact OpenHMM2 octagon below.
HEX_DIRECTION_POINTS = (
    (0, 10),   # TOP_LEFT / LEFT outer point
    (11, 5),   # TOP_LEFT / TOP half point
    (33, 5),   # TOP / TOP_RIGHT half point
    (44, 10),  # TOP_RIGHT / RIGHT outer point
    (44, 42),  # RIGHT / BOTTOM_RIGHT outer point
    (33, 47),  # BOTTOM_RIGHT / BOTTOM half point
    (11, 47),  # BOTTOM / BOTTOM_LEFT half point
    (0, 42),   # BOTTOM_LEFT / LEFT outer point
)
HEX_DIRECTION_CENTER = (22, 26)
HEX_DIRECTION_LUT_W = 45
HEX_DIRECTION_LUT_FIRST_Y = 5
HEX_DIRECTION_LUT_LAST_Y = 47
HEX_DIRECTION_LUT_H = HEX_DIRECTION_LUT_LAST_Y - HEX_DIRECTION_LUT_FIRST_Y + 1
HEX_DIRECTION_CENTER_CODE = 8
HEX_DIRECTION_OUTSIDE = 0xFF


def read_required(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"required local reference is missing: {path}")
    return path.read_text(encoding="utf-8")


def ast_literal_assignment(source: str, name: str, *, function: str | None = None):
    """Return a literal assignment from a module or one named function."""

    tree = ast.parse(source)
    nodes: list[ast.AST]
    if function is None:
        nodes = list(tree.body)
    else:
        matches = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function]
        if not matches:
            raise AssertionError(f"{function}() is absent from battle_pack.py")
        nodes = list(ast.walk(matches[0]))

    for node in nodes:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            value = node.value
            try:
                return ast.literal_eval(value)
            except (ValueError, TypeError) as error:
                raise AssertionError(f"{name} must remain a statically auditable literal") from error
    raise AssertionError(f"literal assignment {name} is absent")


def ast_literal_for_iter(
    source: str,
    target_names: tuple[str, ...],
    *,
    function: str,
):
    """Return the literal iterable of one auditable ``for`` loop."""

    tree = ast.parse(source)
    matches = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function]
    if not matches:
        raise AssertionError(f"{function}() is absent from battle_pack.py")

    for node in ast.walk(matches[0]):
        if not isinstance(node, ast.For) or not isinstance(node.target, (ast.Tuple, ast.List)):
            continue
        names = tuple(
            element.id if isinstance(element, ast.Name) else ""
            for element in node.target.elts
        )
        if names != target_names:
            continue
        try:
            return ast.literal_eval(node.iter)
        except (ValueError, TypeError) as error:
            joined = ", ".join(target_names)
            raise AssertionError(f"for {joined} iterable must remain a statically auditable literal") from error

    raise AssertionError(f"literal for-loop target {target_names!r} is absent from {function}()")


def asm_code_lines(source: str) -> list[str]:
    """Strip comments/blank lines but retain labels and operand spelling."""

    result = []
    for line in source.splitlines():
        line = line.split(";", 1)[0].strip()
        if line:
            result.append(line)
    return result


def canonical_asm_line(line: str) -> str:
    return re.sub(r"\s+", "", line.split(";", 1)[0]).upper()


def canonical_asm(source: str) -> list[str]:
    result: list[str] = []
    for source_line in asm_code_lines(source):
        line = canonical_asm_line(source_line)
        # sjasmplus commonly puts the first instruction on the label line.
        # Treat it as two control-flow items so assertions do not miss it.
        label = re.match(r"^([.A-Z_][.A-Z0-9_]*:)(.+)$", line)
        if label:
            result.extend((label.group(1), label.group(2)))
        else:
            result.append(line)
    return result


def source_block(source: str, start_label: str, end_label: str | None = None) -> str:
    start_match = re.search(rf"(?mi)^\s*{re.escape(start_label)}\s*:\s*", source)
    if start_match is None:
        raise AssertionError(f"ASM label {start_label}: is absent")
    start = start_match.start()
    if end_label is not None:
        end_match = re.search(rf"(?mi)^\s*{re.escape(end_label)}\s*:\s*", source[start_match.end():])
        if end_match is None:
            raise AssertionError(f"ASM end label {end_label}: is absent")
        return source[start:start_match.end() + end_match.start()]

    next_global = re.search(r"(?m)^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*", source[start_match.end():])
    end = len(source) if next_global is None else start_match.end() + next_global.start()
    return source[start:end]


def parse_equates(*sources: str) -> dict[str, str]:
    equates: dict[str, str] = {}
    for source in sources:
        for match in re.finditer(r"(?mi)^\s*([A-Za-z_][A-Za-z0-9_]*)\s+EQU\s+([^;\r\n]+)", source):
            equates[match.group(1).upper()] = match.group(2).strip()
    return equates


def resolve_asm_value(expression: str, equates: dict[str, str], seen: frozenset[str] = frozenset()) -> int:
    """Resolve the small integer EQU expressions used by UI/cache constants."""

    expr = expression.strip().upper()
    expr = re.sub(r"#([0-9A-F]+)", r"0X\1", expr)
    expr = re.sub(r"%([01]+)", r"0B\1", expr)

    def replace_symbol(match: re.Match[str]) -> str:
        symbol = match.group(0).upper()
        if symbol not in equates:
            raise AssertionError(f"cannot resolve ASM value {expression!r}: unknown symbol {symbol}")
        if symbol in seen:
            raise AssertionError(f"recursive EQU while resolving {expression!r}: {symbol}")
        return str(resolve_asm_value(equates[symbol], equates, seen | {symbol}))

    expr = re.sub(r"\b[A-Z_][A-Z0-9_]*\b", replace_symbol, expr)
    if not re.fullmatch(r"[0-9A-FXOB()+\-*/<>&|\s]+", expr):
        raise AssertionError(f"unsafe/unhandled ASM value expression: {expression!r}")
    try:
        return int(eval(expr, {"__builtins__": {}}, {}))
    except (SyntaxError, ValueError, TypeError, ZeroDivisionError) as error:
        raise AssertionError(f"cannot resolve ASM value expression: {expression!r}") from error


def parse_frm_reference(data: bytes, *, dwarf: bool = False) -> dict[str, list[int]]:
    """Independent model of OpenHMM2 MonsterAnimInfo loading and its Dwarf fix."""

    if len(data) < 277 + len(BIN_ANIMATION_NAMES) * 16:
        raise AssertionError("monster FRM BIN is truncated")
    sequences: dict[str, list[int]] = {}
    for index, name in enumerate(BIN_ANIMATION_NAMES):
        count = min(data[243 + index], 16)  # bin_info.cpp:238-244
        if count:
            base = 277 + index * 16
            sequences[name] = list(data[base:base + count])

    # OpenHMM2 fixes the corrupt eight-frame DWARFFRM sequence explicitly.
    if dwarf and len(sequences.get("DEATH", ())) == 8:
        sequences["DEATH"] = list(range(49, 56))
    return sequences


def parse_generated_sequences(source: str) -> dict[tuple[int, str], list[int]]:
    result: dict[tuple[int, str], list[int]] = {}
    pattern = re.compile(
        r"(?mi)^\s*GDBattleSeq(\d+)_([A-Za-z0-9_]+)\s*:\s*DEFB\s+([^;\r\n]+)"
    )
    for match in pattern.finditer(source):
        values = [int(value.strip(), 0) for value in match.group(3).split(",")]
        if not values:
            raise AssertionError(f"empty generated sequence {match.group(0)!r}")
        count, slots = values[0], values[1:]
        if count != len(slots):
            raise AssertionError(
                f"GDBattleSeq{match.group(1)}_{match.group(2)} says {count} frames but emits {len(slots)}"
            )
        result[(int(match.group(1)), match.group(2).upper())] = slots
    return result


def parse_pointer_rows(source: str) -> list[list[str]]:
    match = re.search(
        r"(?mi)^\s*BattleSeqPtrTab\s*:.*?\r?\n"
        r"(?P<body>(?:\s*DEFW\s+[^\r\n]+\r?\n){4})",
        source,
    )
    if match is None:
        raise AssertionError("BattleSeqPtrTab must contain exactly four auditable DEFW rows")
    rows = []
    for line in match.group("body").splitlines():
        operands = line.split(";", 1)[0]
        operands = re.sub(r"(?i)^\s*DEFW\s+", "", operands)
        rows.append([operand.strip().upper() for operand in operands.split(",")])
    return rows


def parse_asm_data_rows(
    source: str,
    label: str,
    directive: str,
    *,
    equates: dict[str, str] | None = None,
) -> list[list[int]]:
    """Parse numeric DEFB/DEFW rows belonging to one global ASM label."""

    block = source_block(source, label)
    values: list[list[int]] = []
    pattern = re.compile(
        rf"(?mi)^(?:\s*[A-Za-z_][A-Za-z0-9_]*\s*:\s*)?\s*{re.escape(directive)}\s+([^;\r\n]+)"
    )
    known = equates if equates is not None else parse_equates(source)
    for match in pattern.finditer(block):
        row = [
            resolve_asm_value(token.strip(), known)
            for token in match.group(1).split(",")
            if token.strip()
        ]
        values.append(row)
    if not values:
        raise AssertionError(f"{label} has no numeric {directive} rows")
    return values


def cxx_trunc_div(value: int, divisor: int) -> int:
    """C++ signed integer division truncates toward zero."""

    return int(value / divisor)


def find_instruction_operand(lines: list[str], prefix: str, *, after: int = 0) -> tuple[int, str]:
    canonical_prefix = prefix.upper()
    for index in range(after, len(lines)):
        line = canonical_asm_line(lines[index])
        if line.startswith(canonical_prefix):
            return index, line[len(canonical_prefix):]
    raise AssertionError(f"ASM instruction {prefix}... is absent")


def open_in_abc(
    base: tuple[int, int],
    point1: tuple[int, int],
    point2: tuple[int, int],
    point3: tuple[int, int],
) -> bool:
    """Literal integer model of battle_cell.cpp's private inABC helper."""

    a = ((point1[0] - base[0]) * (point2[1] - point1[1])
         - (point2[0] - point1[0]) * (point1[1] - base[1]))
    b = ((point2[0] - base[0]) * (point3[1] - point2[1])
         - (point3[0] - point2[0]) * (point2[1] - base[1]))
    c = ((point3[0] - base[0]) * (point1[1] - point3[1])
         - (point1[0] - point3[0]) * (point3[1] - base[1]))

    # The second branch is deliberately strict, exactly as in OpenHMM2. This
    # controls which triangle owns a shared ray and therefore the sword cursor.
    return (a >= 0 and b >= 0 and c >= 0) or (a < 0 and b < 0 and c < 0)


def open_hex_direction(local_x: int, local_y: int) -> int:
    """Return OpenHMM2 AttackDirection as compact clockwise 0..8/#FF."""

    point = (local_x, local_y)
    if point == HEX_DIRECTION_CENTER:
        return HEX_DIRECTION_CENTER_CODE

    for direction, point1 in enumerate(HEX_DIRECTION_POINTS):
        # Open spells the LEFT triangle as centre, coord[1], coord[6], not
        # centre, coord[6], coord[1]. With inABC's strict negative branch this
        # intentionally excludes 31 pixels of the outer-left vertical edge.
        if direction == 7:
            point1 = HEX_DIRECTION_POINTS[0]
            point2 = HEX_DIRECTION_POINTS[7]
        else:
            point2 = HEX_DIRECTION_POINTS[direction + 1]
        if open_in_abc(point, HEX_DIRECTION_CENTER, point1, point2):
            return direction
    return HEX_DIRECTION_OUTSIDE


def expected_hex_direction_lut() -> list[int]:
    return [
        open_hex_direction(local_x, local_y)
        for local_y in range(HEX_DIRECTION_LUT_FIRST_Y, HEX_DIRECTION_LUT_LAST_Y + 1)
        for local_x in range(HEX_DIRECTION_LUT_W)
    ]


def parse_generated_hex_direction_lut(source: str) -> list[int]:
    rows = parse_asm_data_rows(source, "GDBattleHexDirLut", "DEFB")
    return [value & 0xFF for row in rows for value in row]


def assert_ordered_subsequence(
    test: unittest.TestCase,
    lines: list[str],
    expected: tuple[str, ...],
    message: str,
) -> None:
    """Assert exact canonical instructions occur in order, allowing labels between them."""

    cursor = -1
    for instruction in expected:
        try:
            cursor = lines.index(instruction, cursor + 1)
        except ValueError as error:
            raise AssertionError(f"{message}: missing {instruction!r} after item {cursor}") from error


class BattleUiReferenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pack_source = read_required(PACK_PATH)
        cls.asm_source = read_required(BATTLE_ASM_PATH)
        cls.generated_source = read_required(GENERATED_PATH)
        cls.generated_speed_source = read_required(GENERATED_SPEED_PATH)
        cls.generated_objects_source = read_required(GENERATED_OBJECTS_PATH)
        cls.viewport_pack_source = read_required(VIEWPORT_PACK_PATH)

        cls.open_interface = read_required(OPEN_INTERFACE_PATH)
        cls.open_interface_h = read_required(OPEN_INTERFACE_H_PATH)
        cls.open_cell = read_required(OPEN_CELL_PATH)
        cls.open_board = read_required(OPEN_BOARD_PATH)
        cls.open_animation = read_required(OPEN_ANIMATION_PATH)
        cls.open_action = read_required(OPEN_ACTION_PATH)
        cls.open_dialogs = read_required(OPEN_DIALOGS_PATH)
        cls.open_bin_info = read_required(OPEN_BIN_INFO_PATH)
        cls.open_icn = read_required(OPEN_ICN_PATH)
        cls.open_delays = read_required(OPEN_DELAYS_PATH)
        cls.open_math = read_required(OPEN_MATH_PATH)
        cls.open_tools = read_required(OPEN_TOOLS_PATH)
        cls.open_localevent = read_required(OPEN_LOCALEVENT_PATH)
        cls.open_localevent_h = read_required(OPEN_LOCALEVENT_H_PATH)

        tools_path = str(Path(__file__).resolve().parent)
        if tools_path not in sys.path:
            sys.path.insert(0, tools_path)
        spec = importlib.util.spec_from_file_location("battle_pack_ui_reference", PACK_PATH)
        if spec is None or spec.loader is None:
            raise AssertionError(f"cannot import {PACK_PATH}")
        cls.pack = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.pack)

        cls.agg, cls.agg_entries = cls.pack.read_agg_index_with_expansion(cls.pack.AGG_PATH)
        cls.frm_data = [cls.pack.agg_entry(cls.agg, cls.agg_entries, name) for name in UNIT_BIN_NAMES]
        cls.reference_sequences = [
            parse_frm_reference(data, dwarf=index == 3) for index, data in enumerate(cls.frm_data)
        ]
        cls.packer_sequences = [
            cls.pack.parse_frm_bin(data, cls.pack.UNIT_MONID[index])["seqs"]
            for index, data in enumerate(cls.frm_data)
        ]
        cls.loaded_units = cls.pack.load_units(cls.agg, cls.agg_entries)
        cls.generated_sequences = parse_generated_sequences(cls.generated_speed_source)

    def test_local_openhmm2_panel_and_status_reference_is_present(self) -> None:
        reference = self.open_interface
        self.assertRegex(reference, r"_buttonAuto\.setICNInfo\(\s*ICN::TEXTBAR,\s*4,\s*5\s*\)")
        self.assertRegex(reference, r"_buttonSettings\.setICNInfo\(\s*ICN::TEXTBAR,\s*6,\s*7\s*\)")
        self.assertRegex(reference, r"_buttonSkip\.setICNInfo\(\s*ICN::TEXTBAR,\s*0,\s*1\s*\)")
        self.assertIn("_buttonAuto.setPosition( area.x, satusOffsetY )", reference)
        self.assertIn("_buttonSettings.setPosition( area.x, area.y + area.height - settingsRect.height )", reference)
        self.assertIn("status.setPosition( area.x + settingsRect.width, satusOffsetY )", reference)

        self.assertIn("fheroes2::Text _upperText", self.open_interface_h)
        self.assertIn("fheroes2::Text _lowerText", self.open_interface_h)
        self.assertIn("_upperText.draw", reference)
        self.assertIn("_lowerText.draw", reference)

    def test_panel_coordinates_are_exact(self) -> None:
        panel = ast_literal_assignment(self.pack_source, "panel", function="load_battle")
        self.assertEqual(
            tuple(tuple(value) for value in panel),
            EXPECTED_PANEL,
            "battle bottom panel must use the exact TEXTBAR frames and OpenHMM2 coordinates",
        )

        textbar = self.pack.read_icn(self.pack.agg_entry(self.agg, self.agg_entries, "TEXTBAR.ICN"))
        released_sizes = {frame: (textbar[frame][0]["w"], textbar[frame][0]["h"]) for frame in (0, 4, 6, 8, 9)}
        self.assertEqual(
            released_sizes,
            {0: (49, 37), 4: (49, 18), 6: (49, 19), 8: (543, 20), 9: (543, 17)},
            "panel coordinates are defined by the original TEXTBAR dimensions",
        )

        equates = parse_equates(self.asm_source, self.generated_source)
        actual_hit_rects = {
            "auto": tuple(resolve_asm_value(equates[name], equates) for name in (
                "BATTLE_AUTO_X0", "BATTLE_AUTO_Y0", "BATTLE_AUTO_X1", "BATTLE_AUTO_Y1"
            )),
            "settings": tuple(resolve_asm_value(equates[name], equates) for name in (
                "BTLSET_BTN_X0", "BTLSET_BTN_Y0", "BTLSET_BTN_X1", "BTLSET_BTN_Y1"
            )),
            "skip": tuple(resolve_asm_value(equates[name], equates) for name in (
                "BATTLE_SKIP_X0", "BATTLE_SKIP_Y0", "BATTLE_SKIP_X1", "BATTLE_SKIP_Y1"
            )),
        }
        for name in ("auto", "settings", "skip"):
            with self.subTest(control=name):
                self.assertEqual(
                    actual_hit_rects[name],
                    EXPECTED_PANEL_RECTS[name],
                    f"{name} hit rectangle must exactly match its released TEXTBAR sprite",
                )

    def test_troop_count_assets_are_exact_textbar10_and_smallfont_k(self) -> None:
        self.assertIn("return 10;", self.open_interface)
        self.assertIn("AGG::GetICN( ICN::TEXTBAR, GetIndexIndicator( unit ) )", self.open_interface)
        self.assertIn("abbreviateNumber", self.open_interface)
        self.assertIn("FontType::smallWhite()", self.open_interface)

        textbar = self.pack.read_icn(self.pack.agg_entry(self.agg, self.agg_entries, "TEXTBAR.ICN"))
        bar_header, bar_encoded = textbar[10]
        self.assertEqual((bar_header["w"], bar_header["h"]), (20, 11))
        bar_pixels = bytes(self.pack.decode_icn_indices(bar_header, bar_encoded))
        self.assertEqual(len(bar_pixels), 20 * 11)

        small_font = self.pack.read_icn(self.pack.agg_entry(self.agg, self.agg_entries, "SMALFONT.ICN"))
        k_header, k_encoded = small_font[ord("K") - 32]
        self.assertEqual((k_header["w"], k_header["h"]), (9, 8))
        k_pixels = bytes(self.pack.decode_icn_indices(k_header, k_encoded))
        self.assertEqual(len(k_pixels), 9 * 8)

        # Rebuild the resident payload in memory, then compare the actual bytes
        # addressed by both generated descriptors with independent Pillow
        # x1.6 NEAREST results. build_payload does not write generated files.
        from PIL import Image as PillowImage

        def scaled(raw: bytes, width: int, height: int) -> tuple[bytes, int, int]:
            image = PillowImage.frombytes("L", (width, height), raw)
            image = image.resize((round(width * 1.6), round(height * 1.6)), PillowImage.NEAREST)
            return image.tobytes(), image.width, image.height

        expected_bar = scaled(bar_pixels, 20, 11)
        expected_k = scaled(k_pixels, 9, 8)
        self.assertEqual(expected_bar[1:], (32, 18))
        self.assertEqual(expected_k[1:], (14, 13))

        palette = self.pack.read_palette(self.pack.agg_entry(self.agg, self.agg_entries, "KB.PAL"))
        canvas = self.pack.load_battle(palette)
        built = self.pack.build_payload(palette, canvas, self.loaded_units, self.agg, self.agg_entries)
        payload, event_assets = built[0], built[15]
        packed_bar = event_assets["count_badge"]["bar"]
        packed_k = event_assets["count_badge"]["k"]

        for name, descriptor, expected in (
            ("TEXTBAR[10]", packed_bar, expected_bar),
            ("SMALFONT K", packed_k, expected_k),
        ):
            address, width, height = descriptor
            expected_pixels, expected_width, expected_height = expected
            with self.subTest(asset=name):
                self.assertEqual((width, height), (expected_width, expected_height))
                offset = address - self.pack.BATTLE_RAMG_BASE
                self.assertEqual(
                    bytes(payload[offset:offset + width * height]),
                    expected_pixels,
                    f"packed {name} bytes differ from the original ICN scaled x1.6 NEAREST",
                )

        generated_bar = parse_asm_data_rows(self.generated_source, "BattleCountBarSprite", "DEFB")[0]
        generated_k = parse_asm_data_rows(self.generated_source, "BattleCountKSpr", "DEFB")[0]

        def descriptor_row(descriptor: tuple[int, int, int]) -> list[int]:
            address, width, height = descriptor
            return [address & 0xFF, (address >> 8) & 0xFF, (address >> 16) & 0xFF, width, height]

        self.assertEqual(generated_bar, descriptor_row(packed_bar))
        self.assertEqual(generated_k, descriptor_row(packed_k))

    def test_troop_count_offsets_are_derived_from_frm_bin_exactly(self) -> None:
        self.assertIn("troopCountOffsetLeft = getValue<int32_t>( data, 235 )", self.open_bin_info)
        self.assertIn("troopCountOffsetRight = getValue<int32_t>( data, 239 )", self.open_bin_info)
        self.assertIn("rt.x + ( isReflected ? -7 : rt.width - 13 )", self.open_interface)
        self.assertIn("rt.y + rt.height - bar.height() - ( isReflected ? 21 : 9 )", self.open_interface)
        self.assertIn("sx += isReflected ? -xOffset : xOffset", self.open_interface)

        raw_offsets = tuple(struct.unpack_from("<ii", data, 235) for data in self.frm_data)
        self.assertEqual(raw_offsets, ((0, -3), (3, 0), (6, 2), (3, 3)))
        parsed_offsets = tuple(
            (
                unit["info"]["troop_count_offset_left"],
                unit["info"]["troop_count_offset_right"],
            )
            for unit in self.loaded_units
        )
        self.assertEqual(parsed_offsets, raw_offsets)

        anchor_x = self.pack.CELL_W // 2
        anchor_y = self.pack.CELL_H + self.pack.CELL_Y_OFFSET
        logical_offsets = []
        for left, right in raw_offsets:
            logical_offsets.append((
                (
                    self.pack.CELL_W - 13 - anchor_x + left,
                    self.pack.CELL_H - 11 - 9 - anchor_y,
                ),
                (
                    -7 - anchor_x - right,
                    self.pack.CELL_H - 11 - 21 - anchor_y,
                ),
            ))
        expected_logical = (
            ((9, -11), (-26, -23)),
            ((12, -11), (-29, -23)),
            ((15, -11), (-31, -23)),
            ((12, -11), (-32, -23)),
        )
        self.assertEqual(tuple(logical_offsets), expected_logical)

        expected_vertex = [
            [round(value * 25.6) for side in per_type for value in side]
            for per_type in expected_logical
        ]
        self.assertEqual(
            parse_asm_data_rows(self.generated_speed_source, "GDBattleCountOffsetTab", "DEFW"),
            expected_vertex,
            "count badge top-left offsets must be signed FT vertex units relative to the canonical foot anchor",
        )
        self.assertEqual(
            parse_asm_data_rows(self.generated_speed_source, "GDBattleCountBinOffsetTab", "DEFB"),
            [list(pair) for pair in raw_offsets],
            "raw BIN offsets are required for OpenHMM2's occupied-front-cell suppression",
        )

        equates = parse_equates(self.generated_source)
        self.assertEqual(resolve_asm_value(equates["BATTLE_COUNT_BAR_W"], equates), 32)
        self.assertEqual(resolve_asm_value(equates["BATTLE_COUNT_BAR_H"], equates), 18)
        self.assertEqual(resolve_asm_value(equates["BATTLE_COUNT_TEXT_CX"], equates), round(10 * 25.6))
        self.assertEqual(resolve_asm_value(equates["BATTLE_COUNT_TEXT_DY"], equates), round(2 * 25.6))

    def test_troop_count_abbreviation_thresholds_match_open(self) -> None:
        self.assertRegex(self.open_tools, r"std::abs\( num \)\s*>=\s*1000000")
        self.assertRegex(self.open_tools, r"std::abs\( num \)\s*>=\s*1000")
        self.assertIn("std::to_string( num / 1000 ) + 'K'", self.open_tools)

        def abbreviate_16bit(value: int) -> str:
            # BattleUnitState stores an unsigned 16-bit count, so the OpenHMM2
            # million/M branch is unreachable; division remains truncating.
            if value >= 1000:
                return f"{value // 1000}K"
            return str(value)

        self.assertEqual(
            {value: abbreviate_16bit(value) for value in (999, 1000, 1999, 65535)},
            {999: "999", 1000: "1K", 1999: "1K", 65535: "65K"},
        )

    def test_troop_count_abbreviation_asm_when_connected(self) -> None:
        if "BATTLECOUNTKSPR" not in self.asm_source.upper():
            self.skipTest("exact K abbreviation sprite is generated but not connected to battle.asm yet")

        self.assertRegex(
            self.asm_source,
            r"(?i)(?:1000|#0?3E8)\b",
            "connected count renderer must retain OpenHMM2's exact 1000 threshold",
        )
        self.assertRegex(self.asm_source, r"(?i)\bBattleCountKSpr\b")

    def test_old_rect_count_bar_is_removed_when_exact_sprite_is_connected(self) -> None:
        if "BATTLECOUNTBARSPRITE" not in self.asm_source.upper():
            self.skipTest("TEXTBAR[10] descriptor exists, but production still uses the temporary count bar")

        count_generated = source_block(self.generated_source, "BattleCountBarSprite", "Battle_Count_End_DL")
        self.assertNotRegex(count_generated, r"(?i)FT_BEGIN\s+FT_RECTS")
        self.assertNotRegex(self.asm_source, r"(?i)\bBattle_CountBar_(?:Pre|Post)_DL\b")

    def test_troop_count_visibility_and_row_zorder_contract(self) -> None:
        self.assertIn("unitOnCell == nullptr || _flyingUnit == unitOnCell", self.open_interface)
        self.assertIn("_movingUnit != unitOnCell && unitOnCell->isValid()", self.open_interface)
        self.assertIn(
            "unitAnimState == Monster_Info::STATIC || unitAnimState == Monster_Info::IDLE",
            self.open_interface,
        )
        self.assertIn("troopCounter.emplace_back( unitOnCell )", self.open_interface)

        branch_start = self.open_interface.index("std::vector<const Unit *> troopCounter;")
        branch_end = self.open_interface.index("// Render the overlay sprite", branch_start)
        branch = self.open_interface[branch_start:branch_end]
        troop_draw = branch.index("for ( const Unit * unit : troop )")
        count_draw = branch.index("for ( const Unit * unit : troopCounter )")
        downward_draw = branch.index("for ( const Unit * unit : downwardMovingTroop )")
        self.assertLess(troop_draw, count_draw)
        self.assertLess(count_draw, downward_draw)

        def count_visible(
            *, valid: bool, flying: bool, moving: bool, animation: str,
            summoned: bool = False, alpha: int = 255,
        ) -> bool:
            return (
                valid
                and not flying
                and not moving
                and animation in ("STATIC", "IDLE")
                and (not summoned or alpha == 255)
            )

        cases = {
            "static": count_visible(valid=True, flying=False, moving=False, animation="STATIC"),
            "idle": count_visible(valid=True, flying=False, moving=False, animation="IDLE"),
            "attacking": count_visible(valid=True, flying=False, moving=False, animation="ATTACK2"),
            "moving": count_visible(valid=True, flying=False, moving=True, animation="STATIC"),
            "flying": count_visible(valid=True, flying=True, moving=False, animation="STATIC"),
            "dead": count_visible(valid=False, flying=False, moving=False, animation="STATIC"),
            "summoning": count_visible(
                valid=True, flying=False, moving=False, animation="STATIC", summoned=True, alpha=128
            ),
        }
        self.assertEqual(
            cases,
            {
                "static": True,
                "idle": True,
                "attacking": False,
                "moving": False,
                "flying": False,
                "dead": False,
                "summoning": False,
            },
        )

        # Per-row painter's order: stable troops, their counters, then a troop
        # moving down into the row. A moving/attacking stack has no counter,
        # while unrelated static stacks retain theirs during that same action.
        static_units = ("peasant", "sprite")
        row_order = tuple(("unit", unit) for unit in static_units)
        row_order += tuple(("count", unit) for unit in static_units)
        row_order += (("downward", "archer"),)
        self.assertEqual(
            row_order,
            (
                ("unit", "peasant"),
                ("unit", "sprite"),
                ("count", "peasant"),
                ("count", "sprite"),
                ("downward", "archer"),
            ),
        )

    def test_production_count_visibility_is_per_unit_when_connected(self) -> None:
        asm_upper = self.asm_source.upper()
        if "GDBATTLECOUNTOFFSETTAB" not in asm_upper or "BATTLECOUNTBARSPRITE" not in asm_upper:
            self.skipTest("exact count assets/offsets are not connected to the row renderer yet")

        render = source_block(self.asm_source, "Render_Battle", "Battle_RenderCursor")
        self.assertNotRegex(
            render,
            r"(?im)^\s*CALL\s+Battle_ActionActive\s*$\r?\n\s*JP\s+NZ\s*,\s*\.status\b",
            "OpenHMM2 hides only the acting unit's counter, not every counter during an action",
        )
        # The offset fetch and sprite emission may live in a per-row helper,
        # rather than inline in Render_Battle.
        self.assertRegex(self.asm_source, r"(?i)GDBattleCountOffsetTab")
        self.assertRegex(self.asm_source, r"(?i)BattleCountBarSprite")

    def test_generated_hex_direction_lut_is_exact_open_polygon(self) -> None:
        self.assertIn("const int32_t cellHeightVerSide = 32", self.open_cell)
        self.assertIn("const int32_t infl = 12", self.open_cell)
        self.assertIn("const fheroes2::Point oneHalf", self.open_cell)
        self.assertIn("const fheroes2::Point twoHalf", self.open_cell)
        self.assertIn("const fheroes2::Point fourHalf", self.open_cell)
        self.assertIn("const fheroes2::Point fiveHalf", self.open_cell)
        self.assertIn("( a >= 0 && b >= 0 && c >= 0 ) || ( a < 0 && b < 0 && c < 0 )", self.open_cell)
        self.assertEqual(self.open_cell.count("inABC( pt, _coord[0]"), 8)

        expected = expected_hex_direction_lut()
        actual = parse_generated_hex_direction_lut(self.generated_speed_source)
        self.assertEqual(len(actual), HEX_DIRECTION_LUT_W * HEX_DIRECTION_LUT_H)
        self.assertEqual(
            actual,
            expected,
            "GDBattleHexDirLut must be a literal compact encoding of Cell::GetTriangleDirection",
        )

        # These cardinalities catch a full rendered 44x52 hex, whose top and
        # bottom tips Open deliberately excludes from hit-testing.
        self.assertEqual(sum(value != HEX_DIRECTION_OUTSIDE for value in actual), 1764)
        self.assertEqual(actual.count(HEX_DIRECTION_CENTER_CODE), 1)
        self.assertEqual(actual[:HEX_DIRECTION_LUT_W].count(HEX_DIRECTION_OUTSIDE), 22)
        self.assertEqual(actual[-HEX_DIRECTION_LUT_W:].count(HEX_DIRECTION_OUTSIDE), 22)

        hover = source_block(self.asm_source, "Battle_ComputeHover", "Battle_EmitCellShadowVertex")
        hover_canon = canonical_asm(hover)
        self.assertTrue(any("GDBATTLEHEXDIRLUT" in line for line in hover_canon))
        self.assertIn("CALLGDATA_READBYTE", hover_canon)
        for exact_geometry_value in (62, 42, 44):
            self.assertRegex(
                hover,
                rf"(?<![0-9]){exact_geometry_value}(?![0-9])",
                f"exact hover candidate must retain OpenHMM2 geometry value {exact_geometry_value}",
            )

    def test_exhaustive_hex_candidate_matches_open_row_major_board_scan(self) -> None:
        self.assertIn("for ( ; it != end(); ++it )", self.open_board)
        self.assertIn("( *it ).isPositionIncludePoint( pt )", self.open_board)
        self.assertIn("AttackDirection::UNKNOWN != GetTriangleDirection( pt )", self.open_cell)

        actual_lut = parse_generated_hex_direction_lut(self.generated_speed_source)
        expected_lut = expected_hex_direction_lut()

        # Paint every exact polygon in index order and retain the first owner
        # of a shared edge: this is literal Board::GetIndexAbsPosition.
        reference: list[tuple[int, int] | None] = [None] * (640 * 480)
        for cell in range(99):
            row, col = divmod(cell, 11)
            cell_x = 89 - (22 if row & 1 else 0) + 44 * col
            cell_y = 62 + 42 * row
            for local_y in range(HEX_DIRECTION_LUT_FIRST_Y, HEX_DIRECTION_LUT_LAST_Y + 1):
                screen_y = cell_y + local_y
                if not (0 <= screen_y < 443):
                    continue
                lut_row = (local_y - HEX_DIRECTION_LUT_FIRST_Y) * HEX_DIRECTION_LUT_W
                for local_x in range(HEX_DIRECTION_LUT_W):
                    direction = expected_lut[lut_row + local_x]
                    if direction == HEX_DIRECTION_OUTSIDE:
                        continue
                    screen_x = cell_x + local_x
                    if not (0 <= screen_x < 640):
                        continue
                    offset = screen_y * 640 + screen_x
                    if reference[offset] is None:
                        reference[offset] = (cell, direction)

        def try_row(mouse_x: int, row: int, local_y: int) -> tuple[int, int] | None:
            row_x = 89 - (22 if row & 1 else 0)
            relative_x = mouse_x - row_x
            if relative_x < 0 or relative_x > 11 * 44:
                return None

            col, local_x = divmod(relative_x, 44)
            # Board scans the lower cell index first on a shared vertical edge.
            if local_x == 0 and col > 0:
                col -= 1
                local_x = 44
            if col >= 11 or not (HEX_DIRECTION_LUT_FIRST_Y <= local_y <= HEX_DIRECTION_LUT_LAST_Y):
                return None

            lut_index = ((local_y - HEX_DIRECTION_LUT_FIRST_Y) * HEX_DIRECTION_LUT_W
                         + local_x)
            direction = actual_lut[lut_index]
            if direction == HEX_DIRECTION_OUTSIDE:
                return None
            return row * 11 + col, direction

        def production_candidate(mouse_x: int, mouse_y: int) -> tuple[int, int] | None:
            if mouse_y >= 443:
                return None
            relative_y = mouse_y - 62
            if relative_y < 0:
                return None

            row, local_y = divmod(relative_y, 42)
            # At the shared scan line, the preceding row owns the lower index.
            if row > 0 and local_y <= 5:
                hit = try_row(mouse_x, row - 1, local_y + 42)
                if hit is not None:
                    return hit
            if row < 9:
                return try_row(mouse_x, row, local_y)
            return None

        mismatches = []
        for mouse_y in range(480):
            for mouse_x in range(640):
                expected = reference[mouse_y * 640 + mouse_x]
                actual = production_candidate(mouse_x, mouse_y)
                if actual != expected and len(mismatches) < 20:
                    mismatches.append((mouse_x, mouse_y, expected, actual))
        self.assertFalse(
            mismatches,
            f"compact candidate differs from literal Open row-major polygon scan: {mismatches}",
        )

    def test_grid_bake_matches_open_cmbtmisc_frame_and_colour(self) -> None:
        self.assertIn(
            "const fheroes2::Sprite & originalGrid = fheroes2::AGG::GetICN( ICN::CMBTMISC, 0 )",
            self.open_interface,
        )
        self.assertIn("originalGrid.height() + 1", self.open_interface)
        self.assertIn("hexagonSprite, 0, 1", self.open_interface)
        self.assertIn("DrawHexagon( fheroes2::GetColorId( 0x68, 0x8C, 0x04 ) )", self.open_interface)
        self.assertIn(
            "fheroes2::Blit( _hexagonGrid, _battleGround, cell.GetPos().x, cell.GetPos().y )",
            self.open_interface,
        )

        palette = self.pack.read_palette(self.pack.agg_entry(self.agg, self.agg_entries, "KB.PAL"))
        self.assertEqual(palette[226], (0x68, 0x8C, 0x04))

        grid_frames = self.pack.read_icn(self.pack.agg_entry(self.agg, self.agg_entries, "CMBTMISC.ICN"))
        grid_header, grid_encoded = grid_frames[0]
        self.assertEqual((grid_header["w"], grid_header["h"]), (45, 52))
        self.assertTrue(grid_header["frames"] & 0x20, "CMBTMISC[0] must remain the original mono grid")
        grid_mask = self.pack.decode_icn_indices(grid_header, grid_encoded)
        self.assertEqual(sum(value != 0 for value in grid_mask), 150)

        canvas = self.pack.load_battle(palette)
        bg_header, bg_encoded = self.pack.read_icn(
            self.pack.agg_entry(self.agg, self.agg_entries, self.pack.BG_NAME)
        )[0]
        background = self.pack.decode_icn_indices(bg_header, bg_encoded)
        self.assertEqual((bg_header["w"], bg_header["h"]), (640, 443))

        grid_pixels: set[int] = set()
        for cell in range(99):
            cell_x, cell_y = self.pack.cell_pos(cell)
            for source_y in range(grid_header["h"]):
                screen_y = cell_y + 1 + source_y  # inserted transparent top row
                if not (0 <= screen_y < 443):
                    continue
                source_row = source_y * grid_header["w"]
                for source_x in range(grid_header["w"]):
                    if grid_mask[source_row + source_x] == 0:
                        continue
                    screen_x = cell_x + source_x
                    if 0 <= screen_x < 640:
                        grid_pixels.add(screen_y * 640 + screen_x)

        self.assertEqual(len(grid_pixels), 9927, "exact 99-cell grid union below the y=443 clip changed")
        mismatches = []
        for offset in range(640 * 443):
            expected = 226 if offset in grid_pixels else background[offset]
            if canvas[offset] != expected and len(mismatches) < 20:
                mismatches.append((offset % 640, offset // 640, expected, canvas[offset]))
        self.assertFalse(mismatches, f"baked CMBTMISC grid differs from OpenHMM2: {mismatches}")

    def test_hover_and_reach_shadows_use_distinct_open_strengths(self) -> None:
        self.assertIn("_hexagonCursorShadow = DrawHexagonShadow( 2, 1 )", self.open_interface)
        self.assertIn("_hexagonGridShadow = DrawHexagonShadow( 4, 1 )", self.open_interface)
        self.assertIn("_hexagonShadow = DrawHexagonShadow( 4, 2 )", self.open_interface)

        self.assertEqual(ast_literal_assignment(self.pack_source, "SHADOW_ALPHA"), 4)
        hover_alpha = None
        for name in ("HOVER_SHADOW_ALPHA", "CURSOR_SHADOW_ALPHA"):
            try:
                hover_alpha = ast_literal_assignment(self.pack_source, name)
                break
            except AssertionError:
                continue
        self.assertEqual(hover_alpha, 2, "hover shadow needs its own OpenHMM2 transform strength 2")

        equates = parse_equates(self.generated_source)
        reach_symbol = "BATTLE_SHADOW_PAL_RAMG"
        hover_symbol = "BATTLE_HOVER_SHADOW_PAL_RAMG"
        self.assertIn(reach_symbol, equates)
        self.assertIn(hover_symbol, equates)
        self.assertNotEqual(
            resolve_asm_value(equates[reach_symbol], equates),
            resolve_asm_value(equates[hover_symbol], equates),
            "reach alpha4 and hover alpha2 cannot alias one palette",
        )
        self.assertRegex(
            self.generated_source,
            r"(?mi)^\s*FT_PALETTE_SOURCE\s+BATTLE_HOVER_SHADOW_PAL_RAMG\s*$",
        )
        render = source_block(self.asm_source, "Render_Battle", "Battle_RenderCursor")
        self.assertRegex(render, r"(?i)Battle_Hover[^\r\n]*(?:Pal|Shadow)")

    def test_reach_overlay_includes_the_active_origin(self) -> None:
        self.assertRegex(
            self.open_interface,
            r"(?s)for \( const Cell & cell : board \).*?"
            r"Position::GetReachable\( \*_currentUnit, cell\.GetIndex\(\) \).*?"
            r"fheroes2::Blit\( shadowImage",
        )

        render = source_block(self.asm_source, "Render_Battle", "Battle_RenderCursor")
        match = re.search(r"(?ms)^\.rsh\s*:.*?^\.rshnext\s*:", render)
        self.assertIsNotNone(match, "reachable-cell render loop .rsh/.rshnext is absent")
        reach_lines = canonical_asm(match.group(0))
        self.assertTrue(any("BATTLEREACH" in line for line in reach_lines))
        self.assertIn("CALLBATTLE_EMITCELLSHADOWVERTEX", reach_lines)

        # BattleReach uses #FF for the path origin. An explicit draw branch is
        # valid, but #FF must never jump directly to .rshnext.
        for index, line in enumerate(reach_lines[:-1]):
            if line != "CP#FF":
                continue
            following = reach_lines[index + 1:index + 4]
            self.assertFalse(
                any(item in ("JRZ,.RSHNEXT", "JPZ,.RSHNEXT") for item in following),
                "BattleReach #FF is the active origin and OpenHMM2 shades it",
            )

    def test_ai_turn_hides_reach_and_hover_before_the_overlay_loop(self) -> None:
        self.assertRegex(
            self.open_interface,
            r"(?s)_currentUnit == nullptr \|\| \( _currentUnit->GetCurrentControl\(\) & CONTROL_AI \).*?return;",
        )

        render_lines = canonical_asm(source_block(self.asm_source, "Render_Battle", "Battle_RenderCursor"))
        shadow_index = next(index for index, line in enumerate(render_lines) if "BATTLE_SHADOW_PRE_DL" in line)
        ai_indices = [index for index, line in enumerate(render_lines) if line == "CALLBATTLE_AICONTROLSACTIVE"]
        self.assertTrue(ai_indices, "battle renderer never checks whether AI owns the current unit")
        self.assertLess(
            ai_indices[0],
            shadow_index,
            "OpenHMM2 suppresses reach/hover before drawing any field shadow on an AI turn",
        )
        self.assertTrue(
            any(
                re.match(r"(?:JR|JP)NZ,", line)
                for line in render_lines[ai_indices[0] + 1:ai_indices[0] + 5]
            ),
            "AIControlsActive must conditionally bypass the complete reach/hover branch",
        )

    def test_war_fly_cursor_contract_when_generated(self) -> None:
        equates = parse_equates(self.generated_objects_source, self.asm_source)
        fly_symbol = "CURSOR_BATTLE_FLY_INDEX"
        if fly_symbol not in equates:
            self.skipTest("WAR_FLY cursor symbol has not been generated yet")

        self.assertIn(
            "return _currentUnit->isFlying() ? Cursor::WAR_FLY : Cursor::WAR_MOVE",
            self.open_interface,
        )
        base = resolve_asm_value(equates["CURSOR_BATTLE_BASE_INDEX"], equates)
        fly = resolve_asm_value(equates[fly_symbol], equates)
        scroll = resolve_asm_value(equates["CURSOR_SCROLL_BASE_INDEX"], equates)
        count = resolve_asm_value(equates["CURSOR_SPRITE_COUNT"], equates)
        self.assertEqual(fly, base + 11, "WAR_FLY should append without renumbering the sword cursors")
        self.assertLess(fly, scroll)
        self.assertLess(fly, count)

        tree = ast.parse(self.viewport_pack_source)
        battle_cursor_tuples = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.For) or not isinstance(node.target, ast.Name) or node.target.id != "cf":
                continue
            try:
                values = tuple(ast.literal_eval(node.iter))
            except (ValueError, TypeError):
                continue
            if {0, 1, 3, 5, 6}.issubset(values):
                battle_cursor_tuples.append(values)
        self.assertTrue(battle_cursor_tuples, "CMSECO battle cursor manifest is not statically auditable")
        self.assertTrue(any(2 in values for values in battle_cursor_tuples), "CMSECO[2] WAR_FLY is not packed")

        cursor_frames = self.pack.read_icn(self.pack.agg_entry(self.agg, self.agg_entries, "CMSECO.ICN"))
        fly_header = cursor_frames[2][0]
        self.assertEqual((fly_header["w"], fly_header["h"]), (21, 24))

        cursor = canonical_asm(source_block(self.asm_source, "Battle_RenderCursor", "Battle_SwordCursor"))
        self.assertTrue(any(fly_symbol in line for line in cursor))
        exact_sprite_test = "CPBATTLE_STATUS_MOVE_BASE+2" in cursor
        active_type_test = "CP2" in cursor and any("BATTLEACTIVEUNIT" in line for line in cursor)
        self.assertTrue(
            exact_sprite_test or active_type_test,
            "WAR_FLY must be selected only for roster type 2 Sprite",
        )

    def test_open_panel_pressed_and_completed_click_reference_is_exact(self) -> None:
        for button in ("Auto", "Settings", "Skip"):
            with self.subTest(button=button):
                self.assertRegex(
                    self.open_interface,
                    rf"_button{button}\.drawOnState\(\s*"
                    rf"le\.isMouseLeftButtonPressedAndHeldInArea\(\s*_button{button}\.area\(\)\s*\)\s*\)",
                    f"OpenHMM2 must select the pressed {button} frame only for press-origin + current-inside",
                )

        held_match = re.search(
            r"(?s)bool\s+isMouseLeftButtonPressedAndHeldInArea\(\s*const\s+fheroes2::Rect\s*&\s*area\s*\)\s*const\s*"
            r"\{(?P<body>.*?)\n\s*\}",
            self.open_localevent_h,
        )
        self.assertIsNotNone(held_match, "local OpenHMM2 held-in-area predicate is absent")
        held_body = held_match.group("body")
        self.assertIn("isMouseLeftButtonPressedInArea( area )", held_body)
        self.assertIn("isMouseCursorPosInArea( area )", held_body)

        click_start = self.open_localevent.find("bool LocalEvent::MouseClickLeft( const fheroes2::Rect & area )")
        click_end = self.open_localevent.find("bool LocalEvent::MouseClickMiddle", click_start)
        self.assertGreaterEqual(click_start, 0, "local OpenHMM2 completed area-click function is absent")
        self.assertGreater(click_end, click_start, "cannot isolate OpenHMM2 completed area-click function")
        click_body = self.open_localevent[click_start:click_end]
        press_check = click_body.find("area & _mousePressLeftPos")
        release_check = click_body.find("area & _mouseReleaseLeftPos")
        self.assertGreaterEqual(press_check, 0, "Open completed click no longer requires press-origin inside")
        self.assertGreater(release_check, press_check, "Open completed click must also require release-inside")

    def test_pressed_textbar_frames_are_packed_and_rendered_exactly(self) -> None:
        packed = ast_literal_for_iter(
            self.pack_source,
            ("frame", "x", "y"),
            function="build_payload",
        )
        self.assertEqual(
            tuple(tuple(item) for item in packed),
            EXPECTED_PANEL_PRESSED,
            "packer must use TEXTBAR[5/7/1] at the exact Auto/Settings/Skip positions",
        )
        self.assertRegex(
            self.pack_source,
            r'(?s)["\']panel_pressed["\']\s*:\s*panel_pressed',
            "packed pressed frames must feed generated production descriptors",
        )

        textbar = self.pack.read_icn(self.pack.agg_entry(self.agg, self.agg_entries, "TEXTBAR.ICN"))
        expected_sizes = {5: (49, 18), 7: (49, 19), 1: (49, 37)}
        for frame, _x, _y in EXPECTED_PANEL_PRESSED:
            header, encoded = textbar[frame]
            with self.subTest(frame=frame):
                self.assertEqual((header["w"], header["h"]), expected_sizes[frame])
                decoded = self.pack.decode_icn_indices(header, encoded)
                self.assertNotIn(
                    self.pack.TRANSPARENT,
                    decoded,
                    f"TEXTBAR[{frame}] must be an opaque replacement over the baked released frame",
                )

        expected_layouts = ((49, 18, 0, 443), (49, 19, 0, 461), (49, 37, 591, 443))
        for index, (width, height, x, y) in enumerate(expected_layouts):
            end_label = f"GDBattle_PanelPressed{index + 1}_DL" if index < 2 else "GDBattleEventCacheEnd"
            block = canonical_asm(
                source_block(self.generated_speed_source, f"GDBattle_PanelPressed{index}_DL", end_label)
            )
            with self.subTest(generated=index):
                self.assertIn("FT_BEGINFT_BITMAPS", block)
                self.assertIn(f"FT_BITMAP_LAYOUTFT_PALETTED4444,{width},{height}", block)
                self.assertIn(f"FT_VERTEX2F{x * 256 // 10},{y * 256 // 10}", block)
                self.assertIn("FT_END", block)
                self.assertRegex(
                    self.generated_source,
                    rf"(?mi)^\s*Battle_PanelPressed{index}_DL\s+EQU\s+BATTLE_EVENT_CACHE\s*\+\s*"
                    rf"\(GDBattle_PanelPressed{index}_DL\s*-\s*GDBattleEventCache\)\s*$",
                    "pressed DL must be addressed through the lower-RAM event cache",
                )

        pointer_block = canonical_asm(source_block(self.generated_source, "BattlePanelPressedTab"))
        self.assertIn(
            "DEFWBATTLE_PANELPRESSED0_DL,BATTLE_PANELPRESSED1_DL,BATTLE_PANELPRESSED2_DL",
            pointer_block,
        )
        equates = parse_equates(self.asm_source, self.generated_source, self.generated_speed_source)
        self.assertEqual(resolve_asm_value(equates["BATTLE_PANEL_PRESSED_DL_SIZE"], equates), 24)

        render = canonical_asm(source_block(self.asm_source, "Render_Battle", "Battle_RenderCursor"))
        result_gate = render.index("JPNZ,.RESULT_UNITS")
        pressed_call = render.index("CALLBATTLE_RENDERPANELPRESSED")
        self.assertLess(result_gate, pressed_call, "result modal must not inherit a live panel press")

    def test_panel_capture_matches_open_drag_and_release_semantics(self) -> None:
        equates = parse_equates(self.asm_source, self.generated_source, self.generated_speed_source)
        base = resolve_asm_value(equates["BATTLE_STATUS_BUTTON_BASE"], equates)
        count = resolve_asm_value(equates["BATTLE_STATUS_BUTTON_COUNT"], equates)
        self.assertEqual((base, count), (17, 3))

        update = canonical_asm(source_block(self.asm_source, "Battle_Update", "Battle_MoveActive"))
        human = update[update.index(".HUMANINPUT:"):update.index(".RESULT_WAIT:")]
        assert_ordered_subsequence(
            self,
            human,
            (
                "CALLINPUT_MOUSELMB",
                "JPNZ,.PRESSED",
                "LDA,(BATTLEEXITLATCH)",
                "LDC,A",
                "XORA",
                "LD(BATTLEEXITLATCH),A",
                "LDA,C",
                "CPBATTLE_STATUS_BUTTON_BASE",
                "JRC,.INPUTRET",
                "LDA,(BATTLESTATUSMSG)",
                "CPC",
                "JRNZ,.INPUTRET",
                "LDA,C",
                "CPBATTLE_STATUS_BUTTON_BASE+1",
                "JPC,.AUTOON",
                "JPZ,.SETOPEN",
                "JP.SKIPTURN",
            ),
            "panel actions must occur only on release in the press-origin button",
        )

        pressed = update[update.index(".PRESSED:"):update.index(".FIELDPRESS:")]
        assert_ordered_subsequence(
            self,
            pressed,
            (
                "LDA,(BATTLEEXITLATCH)",
                "ORA",
                "JRZ,.NEWCLICK",
                "XORA",
                "RET",
                "LDA,(BATTLESTATUSMSG)",
                "CPBATTLE_STATUS_BUTTON_BASE",
                "JRC,.FIELDPRESS",
                "CPBATTLE_STATUS_BUTTON_BASE+BATTLE_STATUS_BUTTON_COUNT",
                "JRNC,.FIELDPRESS",
                "LD(BATTLEEXITLATCH),A",
                "XORA",
                "RET",
            ),
            "initial panel press must capture its button without activating it",
        )
        capture_store = pressed.index("LD(BATTLEEXITLATCH),A")
        capture_return = pressed.index("RET", capture_store)
        self.assertFalse(
            any(token in line for line in pressed[capture_store:capture_return] for token in (".AUTOON", ".SETOPEN", ".SKIPTURN")),
            "LMB-down must not activate a completed-click panel button",
        )

        visual = canonical_asm(source_block(self.asm_source, "Battle_RenderPanelPressed", "Battle_RenderEventLine"))
        assert_ordered_subsequence(
            self,
            visual,
            (
                "LDA,(BATTLESTATUSMSG)",
                "LDHL,BATTLEEXITLATCH",
                "CP(HL)",
                "RETNZ",
                "SUBBATTLE_STATUS_BUTTON_BASE",
                "RETC",
                "CPBATTLE_STATUS_BUTTON_COUNT",
                "RETNC",
                "LDDE,BATTLEPANELPRESSEDTAB",
                "LDBC,BATTLE_PANEL_PRESSED_DL_SIZE",
                "JPRENDER_CMDBUFCOPY",
            ),
            "pressed visual must require both the original capture and current-inside status",
        )

        def begin_press(capture: int, status: int) -> int:
            if capture:
                return capture
            return status if base <= status < base + count else 1

        def is_pressed(capture: int, status: int) -> bool:
            return base <= capture < base + count and capture == status

        def release(capture: int, status: int) -> int | None:
            return capture - base if base <= capture < base + count and capture == status else None

        auto = base
        capture = begin_press(0, auto)
        self.assertTrue(is_pressed(capture, auto), "press-inside must select TEXTBAR[5]")
        self.assertFalse(is_pressed(capture, 0), "drag-out must restore the released frame")
        self.assertTrue(is_pressed(capture, auto), "drag-back must restore the pressed frame without losing capture")
        self.assertEqual(release(capture, auto), 0, "release-inside after drag-back must activate Auto")
        self.assertIsNone(release(capture, 0), "release-outside must cancel")
        outside_capture = begin_press(0, 0)
        self.assertFalse(is_pressed(outside_capture, auto), "press-outside then drag-in must not synthesize capture")
        self.assertIsNone(release(outside_capture, auto), "press-origin outside must never activate on release-inside")

    def test_status_text_baselines_match_open_exactly(self) -> None:
        self.assertRegex(
            self.open_interface,
            r"_upperText\.draw\(\s*x\s*\+\s*\(\s*width\s*-\s*_upperText\.width\(\)\s*\)\s*/\s*2\s*,\s*y\s*\+\s*4\s*,",
        )
        self.assertRegex(
            self.open_interface,
            r"_lowerText\.draw\(\s*x\s*\+\s*\(\s*width\s*-\s*_lowerText\.width\(\)\s*\)\s*/\s*2\s*,\s*"
            r"y\s*\+\s*_upperBackground\.height\(\)\s*,",
        )

        equates = parse_equates(self.asm_source, self.generated_source, self.generated_speed_source)
        self.assertEqual(
            resolve_asm_value(equates["BATTLE_EVT_Y"], equates),
            447 * 256 // 10,
            "upper action/status text is Open status.y(443) + 4 = logical y 447",
        )
        self.assertEqual(
            resolve_asm_value(equates["BATTLE_HOVER_Y"], equates),
            463 * 256 // 10,
            "lower hover text is Open status.y(443) + TEXTBAR[8].height(20) = logical y 463",
        )

        vertices_match = re.search(
            r"(?ms)^\s*BattleStatusButtonVertTab\s*:.*?(?=^\s*BATTLE_STATUS_BUTTON_COUNT\s+EQU)",
            self.generated_source,
        )
        self.assertIsNotNone(vertices_match, "generated lower status vertices are absent")
        vertex_y = [
            int(value)
            for value in re.findall(r"(?mi)^\s*FT_VERTEX2F\s+[^,]+,\s*(\d+)\s*$", vertices_match.group(0))
        ]
        self.assertEqual(vertex_y, [463 * 256 // 10] * 3)

    def test_turn_number_is_the_zero_status_fallback(self) -> None:
        self.assertRegex(
            self.open_interface,
            r'(?s)statusMsg\s*=\s*_\(\s*"Turn %\{turn\}"\s*\)\s*;\s*'
            r'StringReplace\(\s*statusMsg\s*,\s*"%\{turn\}"\s*,\s*arena\.GetTurnNumber\(\)\s*\)',
            "Open GetBattleCursor must retain the Turn N fallback",
        )
        self.assertRegex(
            self.pack_source,
            r'(?m)^\s*["\']turn["\']\s*:\s*bake\(\s*["\']Turn ["\']\s*\)\s*,?\s*$',
            "packer must generate the literal Turn head used with dynamic BattleRound",
        )

        turn_descriptor = source_block(
            self.generated_speed_source,
            "GDBattleTurnHead",
            "GDBattle_PanelPressed0_DL",
        )
        self.assertRegex(turn_descriptor, r"(?mi)^\s*DEFB\s+[^;\r\n]*,\s*75\s*,\s*22\s*$")
        self.assertRegex(
            self.generated_source,
            r"(?mi)^\s*BattleTurnHead\s+EQU\s+BATTLE_EVENT_CACHE\s*\+\s*"
            r"\(GDBattleTurnHead\s*-\s*GDBattleEventCache\)\s*$",
            "Turn descriptor must be addressed through the relocated event cache",
        )

        turn = canonical_asm(source_block(self.asm_source, "Battle_RenderTurnStatus", "Battle_StatusHeadAddr"))
        assert_ordered_subsequence(
            self,
            turn,
            (
                "LDA,(BATTLEROUND)",
                "LDL,A",
                "LDH,0",
                "PUSHHL",
                "LDDE,BATTLEEVTDIGITTAB+3",
                "CALLBATTLE_ARMYINFONUMW",
                "LDHL,BATTLETURNHEAD",
                "CALLBATTLE_EVTENTW",
                "CALLBATTLE_SETCENTEREDPENX",
                "LDHL,BATTLE_HOVER_Y",
                "LD(RESPENY),HL",
                "CALLBATTLE_COPYSTATUSBEGIN",
                "LDHL,BATTLETURNHEAD",
                "CALLBATTLE_DRAWEVTSPRITE",
                "POPHL",
                "CALLBATTLE_ARMYINFODRAWNUM",
                "JPBATTLE_COPYSTATUSEND",
            ),
            "Turn N must combine the cached head with the live round and real digit widths",
        )

        render = canonical_asm(source_block(self.asm_source, "Render_Battle", "Battle_RenderCursor"))
        fallback_start = render.index(".ST_LOWER:")
        fallback = render[fallback_start:fallback_start + 20]
        assert_ordered_subsequence(
            self,
            fallback,
            (
                "CALLBATTLE_ACTIONACTIVE",
                "JRNZ,.NO_STATUS",
                "LDA,(BATTLESTATUSMSG)",
                "ORA",
                "JRNZ,.ST_HAVE_MSG",
                "CALLBATTLE_RENDERTURNSTATUS",
                "JR.NO_STATUS",
                ".ST_HAVE_MSG:",
            ),
            "BattleStatusMsg==0 must render Turn N; actionable hover messages must bypass it",
        )

    def test_modal_cache_ids_are_disjoint(self) -> None:
        equates = parse_equates(self.asm_source, self.generated_source)

        info_lines = asm_code_lines(source_block(self.asm_source, "Battle_ArmyInfoOpen", "Battle_AIExitHit"))
        info_canon = [canonical_asm_line(line) for line in info_lines]
        unit_base = None
        for type_load, instruction in enumerate(info_canon):
            if instruction != "LDA,(ARMYINFOTYPE)":
                continue
            for line in info_canon[type_load + 1:type_load + 5]:
                if line == "INCA":
                    unit_base = 1
                    break
                if line.startswith("ADDA,") and line != "ADDA,A":
                    unit_base = resolve_asm_value(line[len("ADDA,"):], equates)
                    break
            if unit_base is not None:
                break
        self.assertIsNotNone(unit_base, "ArmyInfo cache ID must be an auditable type + base mapping")
        unit_ids = set(range(int(unit_base), int(unit_base) + 4))

        settings_lines = canonical_asm(source_block(self.asm_source, "Battle_SettingsOpen", "Battle_HelpOpen"))
        loaded_index = settings_lines.index("LDA,(ARMYINFOLOADED)")
        self.assertTrue(settings_lines[loaded_index + 1].startswith("CP"), "Settings cache lookup must compare one ID")
        settings_operand = settings_lines[loaded_index + 1][len("CP"):]
        settings_id = resolve_asm_value(settings_operand, equates)
        self.assertIn(
            f"LDA,{settings_operand}",
            settings_lines,
            "Settings must store the same cache ID it compares",
        )

        help_lines = canonical_asm(source_block(self.asm_source, "Battle_HelpOpen", "Battle_BtnHelpScan"))
        _, help_operand = find_instruction_operand(help_lines, "ADDA,")
        help_base = resolve_asm_value(help_operand, equates)
        help_ids = set(range(help_base, help_base + 9))
        result_ids = {0}

        owners = {
            "result": result_ids,
            "unit info": unit_ids,
            "settings": {settings_id},
            "help": help_ids,
        }
        overlaps = []
        owner_names = list(owners)
        for left_index, left in enumerate(owner_names):
            for right in owner_names[left_index + 1:]:
                common = owners[left] & owners[right]
                if common:
                    overlaps.append(f"{left}/{right}: {sorted(common)}")
        self.assertFalse(
            overlaps,
            "ArmyInfoLoaded IDs must be globally unique; collisions: " + "; ".join(overlaps),
        )

    def test_live_lmb_outside_field_is_ignored(self) -> None:
        update_lines = canonical_asm(source_block(self.asm_source, "Battle_Update", "Battle_CheckAutoClick"))
        checks: list[tuple[int, str]] = []
        for index in range(len(update_lines) - 2):
            if update_lines[index] == "LDA,(BATTLEHOVERCELL)" and update_lines[index + 1] == "CP#FF":
                branch = update_lines[index + 2]
                match = re.fullmatch(r"(?:JR|JP)Z,([.A-Z0-9_]+)", branch)
                if match:
                    checks.append((index, match.group(1)))
        self.assertTrue(checks, "live human LMB path must explicitly handle BattleHoverCell=#FF")

        # The relevant check is the one after the new-click latch and panel buttons.
        index, target = checks[-1]
        self.assertNotEqual(
            target,
            ".EXIT",
            "LMB outside the live battlefield must be ignored, never routed to battle exit",
        )
        try:
            target_index = next(
                candidate
                for candidate in range(index + 3, len(update_lines))
                if update_lines[candidate].startswith(f"{target}:")
            )
        except StopIteration as error:
            raise AssertionError(f"outside-field branch target {target}: is absent") from error
        tail = update_lines[target_index + 1:target_index + 18]
        self.assertIn("RET", tail, f"outside-field handler {target} must return without changing GameMode")
        self.assertFalse(
            any(line in ("JR.EXIT", "JP.EXIT") for line in tail[:tail.index("RET") + 1]),
            f"outside-field handler {target} must not forward to .exit",
        )

    def test_local_openhmm2_animation_reference_is_complete(self) -> None:
        # Open creates all three melee and all three ranged directional vectors.
        for group in (
            "ATTACK1", "ATTACK1_END", "ATTACK2", "ATTACK2_END", "ATTACK3", "ATTACK3_END",
            "SHOOT1", "SHOOT1_END", "SHOOT2", "SHOOT2_END", "SHOOT3", "SHOOT3_END",
        ):
            with self.subTest(group=group):
                self.assertRegex(
                    self.open_animation,
                    rf"appendFrames\([^;\n]+MonsterAnimInfo::{group}\s*\)",
                    f"local OpenHMM2 no longer exposes {group}",
                )
        for group in ("STATIC", "MOVE_MAIN", "DEATH", "WINCE_UP", "WINCE_END"):
            with self.subTest(group=group):
                self.assertIn(f"MonsterAnimInfo::{group}", self.open_animation)
        self.assertIn("Bin_Info::MonsterAnimInfo::IDLE1", self.open_animation)
        self.assertIn("_monsterInfo.idleAnimationCount", self.open_animation)

    def test_open_result_animation_sequences_and_delay_are_exact(self) -> None:
        # ICN::getAnimatedIcnIndex defines the visible 1-based frame loops.
        for sequences in EXPECTED_RESULT_ANIMATION_SEQUENCES.values():
            for icn_name, first, last, _loop in sequences:
                stem = icn_name.removesuffix(".ICN")
                with self.subTest(icn=stem):
                    self.assertEqual(first, 1)
                    self.assertRegex(
                        self.open_icn,
                        rf"(?s)case\s+{re.escape(stem)}\s*:.*?"
                        rf"return\s+1\s*\+\s*currentFrameNumber\s*%\s*{last}\s*;",
                        f"local OpenHMM2 no longer maps {stem} to frames 1..{last}",
                    )
                    frames = self.pack.read_icn(self.pack.agg_entry(self.agg, self.agg_entries, icn_name))
                    self.assertEqual(
                        len(frames),
                        last + 1,
                        f"{icn_name} must contain base frame 0 plus visible frames 1..{last}",
                    )

        # Victory is one looping sequence. Defeat exhausts LOS1 and LOS2 once,
        # then remains in the LOS3 loop.
        self.assertRegex(
            self.open_dialogs,
            r"(?s)if\s*\(\s*res1\s*&\s*RESULT_WINS\s*\).*?"
            r"sequence\.push\(\s*ICN::WINCMBT\s*,\s*true\s*\)",
        )
        self.assertRegex(
            self.open_dialogs,
            r"(?s)else\s*\{\s*sequence\.push\(\s*ICN::CMBTLOS1\s*,\s*false\s*\)\s*;\s*"
            r"sequence\.push\(\s*ICN::CMBTLOS2\s*,\s*false\s*\)\s*;\s*"
            r"sequence\.push\(\s*ICN::CMBTLOS3\s*,\s*true\s*\)",
        )
        self.assertRegex(
            self.open_dialogs,
            r"(?s)setupAnimation.*?GetICN\(\s*sequence\.id\(\)\s*,\s*0\s*\).*?"
            r"GetICN\(\s*sequence\.id\(\)\s*,\s*1\s*\)",
            "each result sequence starts by restoring frame 0 and drawing visible frame 1",
        )
        self.assertRegex(
            self.open_dialogs,
            r"validateAnimationDelay\(\s*Game::DelayType::BATTLE_DIALOG_DELAY\s*\).*?"
            r"sequence\.nextFrame\(\)",
        )
        self.assertRegex(
            self.open_delays,
            rf"setDelay\(\s*DelayType::BATTLE_DIALOG_DELAY\s*,\s*{RESULT_ANIMATION_DELAY_MS}\s*\)",
        )

    def test_result_generator_declares_the_exact_open_sequence_manifest(self) -> None:
        actual = ast_literal_assignment(self.pack_source, "RESULT_ANIMATION_SEQUENCES")
        self.assertEqual(
            actual,
            EXPECTED_RESULT_ANIMATION_SEQUENCES,
            "packer result manifest must be victory WINCMBT[1..20] loop and "
            "defeat LOS1[1..30] -> LOS2[1..29] -> LOS3[1..22] loop",
        )

        # A declaration which is never consumed is not a generator contract.
        tree = ast.parse(self.pack_source)
        references = sum(
            1
            for node in ast.walk(tree)
            if isinstance(node, ast.Name) and node.id == "RESULT_ANIMATION_SEQUENCES"
        )
        self.assertGreaterEqual(
            references,
            2,
            "RESULT_ANIMATION_SEQUENCES must drive payload/metadata generation, not sit unused",
        )

    def test_result_generator_emits_streamable_nonstatic_frame_metadata(self) -> None:
        tree = ast.parse(self.pack_source)
        string_literals = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        generated_upper = self.generated_source.upper()

        for sequences in EXPECTED_RESULT_ANIMATION_SEQUENCES.values():
            for icn_name, first, last, _loop in sequences:
                stem = icn_name.removesuffix(".ICN")
                with self.subTest(icn=icn_name):
                    self.assertTrue(
                        icn_name in string_literals,
                        f"packer never opens {icn_name}; a static baked banner cannot animate it",
                    )
                    marker = generated_upper.find(stem)
                    self.assertGreaterEqual(
                        marker,
                        0,
                        f"generated battle metadata does not identify streamed {icn_name} frames",
                    )
                    window = generated_upper[max(0, marker - 160):marker + 320]
                    self.assertRegex(
                        window,
                        rf"(?s)\b{first}\b.*\b{last}\b|\b{last}\b.*\b{first}\b",
                        f"generated metadata does not expose exact {stem}[{first}..{last}] bounds",
                    )

        delay_equate = re.search(
            rf"(?mi)^\s*BATTLE_RESULT_ANIM_DELAY_MS\s+EQU\s+{RESULT_ANIMATION_DELAY_MS}\b",
            self.generated_source,
        )
        self.assertIsNotNone(
            delay_equate,
            "the original result animation cadence is exactly 75 ms",
        )
        metadata_symbols = set(
            match.group(1).upper()
            for match in re.finditer(
                r"(?mi)^\s*((?:Battle|BATTLE_)[A-Za-z0-9_]*Result[A-Za-z0-9_]*Anim[A-Za-z0-9_]*)\s*(?::|EQU\b)",
                self.generated_source,
            )
        )
        self.assertGreaterEqual(
            len(metadata_symbols),
            4,
            "generated include needs auditable result-animation sequence/frame stream metadata",
        )

    def test_result_runtime_ticks_streams_and_selects_defeat_dialog(self) -> None:
        init = canonical_asm(source_block(self.asm_source, "Battle_ResultAnimInit"))
        tick = canonical_asm(source_block(self.asm_source, "Battle_ResultAnimTick"))

        self.assertIn("LDA,(BATTLERESULT)", init)
        self.assertIn("CP2", init, "BattleResult=2 must select the defeat stream, not the victory banner")
        init_text = "\n".join(init)
        self.assertRegex(init_text, r"(?:WIN|VICTORY)", "result init never selects victory metadata")
        self.assertRegex(init_text, r"(?:LOS|LOSE|DEFEAT)", "result init never selects defeat metadata")

        stream_calls = [line for line in tick if line.startswith("CALL") and "STREAM" in line]
        self.assertTrue(
            stream_calls,
            "Battle_ResultAnimTick must stream the current banner frame into RAM_G",
        )
        self.assertTrue(
            any("RESULT" in line and ("FRAME" in line or "ANIM" in line) for line in tick),
            "result tick has no auditable sequence/frame state",
        )
        self.assertTrue(
            "INCA" in tick or "INCHL" in tick or any("ADVANCE" in line for line in tick),
            "result tick never advances beyond one static banner frame",
        )

        update = canonical_asm(source_block(self.asm_source, "Battle_Update", "Battle_MoveActive"))
        result_wait = update.index(".RESULT_WAIT:")
        self.assertIn(
            "CALLBATTLE_RESULTANIMTICK",
            update[result_wait:result_wait + 35],
            "the modal result loop must keep advancing the 75-ms animation while waiting for OK",
        )

    def test_generator_declares_full_animation_group_catalog(self) -> None:
        actual = tuple(ast_literal_assignment(self.pack_source, "ANIM_GROUPS"))
        missing = [group for group in FULL_ANIMATION_GROUPS if group not in actual]
        self.assertFalse(
            missing,
            "battle_pack.ANIM_GROUPS silently omits OpenHMM2 groups: " + ", ".join(missing),
        )
        self.assertEqual(len(actual), len(set(actual)), "ANIM_GROUPS contains duplicate group codes")

        generated_count = re.search(r"(?mi)^\s*BATTLE_NGROUPS\s+EQU\s+(\d+)", self.generated_source)
        self.assertIsNotNone(generated_count, "generated_battle.inc lacks BATTLE_NGROUPS")
        self.assertEqual(
            int(generated_count.group(1)),
            len(actual),
            "generated_battle.inc is stale: BATTLE_NGROUPS differs from battle_pack.py",
        )
        for index, group in enumerate(actual):
            with self.subTest(group=group):
                self.assertRegex(
                    self.generated_source,
                    rf"(?mi)^\s*BATTLE_GRP_{group}\s+EQU\s+{index}\s*(?:;.*)?$",
                    f"generated group code for {group} is missing/stale",
                )

    def test_generator_loads_every_original_group_for_each_type(self) -> None:
        """Non-shooters have zero SHOOT data in the original BIN, not fake frames.

        The SHOOT columns still have to exist in the global table. Only Archer
        must have nonzero SHOOT sequences because it is the sole shooter in the
        current four-type roster.
        """

        for unit_index, unit_name in enumerate(UNIT_NAMES):
            expected = {
                group: frames
                for group, frames in self.reference_sequences[unit_index].items()
                if group in FULL_ANIMATION_GROUPS and frames
            }
            for derived, source_groups in DERIVED_ANIMATION_GROUPS.get(unit_index, {}).items():
                expected[derived] = [
                    frame
                    for source_group in source_groups
                    for frame in self.reference_sequences[unit_index].get(source_group, ())
                ]
            actual = self.loaded_units[unit_index]["seqs"]
            missing = sorted(set(expected) - set(actual))
            with self.subTest(unit=unit_name, contract="complete group set"):
                self.assertFalse(
                    missing,
                    f"{unit_name} silently falls back to STATIC for original groups: {', '.join(missing)}",
                )
            if missing:
                continue
            for group, frames in expected.items():
                with self.subTest(unit=unit_name, group=group):
                    self.assertEqual(actual[group], frames, f"{unit_name} {group} differs from local OpenHMM2 BIN")

            unexpected = set(actual) - set(expected)
            self.assertFalse(
                unexpected,
                f"{unit_name} generator invents animation groups absent from its original BIN: {sorted(unexpected)}",
            )

    def test_sprite_flight_aliases_are_exact_open_derived_sequences(self) -> None:
        self.assertIn(
            "appendFrames( _flying.start, Bin_Info::MonsterAnimInfo::MOVE_START )",
            self.open_animation,
        )
        self.assertIn(
            "appendFrames( _flying.end, Bin_Info::MonsterAnimInfo::MOVE_STOP )",
            self.open_animation,
        )
        self.assertRegex(
            self.open_interface,
            r"SwitchAnimation\(\s*\{\s*Monster_Info::FLY_LAND,\s*Monster_Info::STAND_STILL\s*\}\s*\)",
        )

        sprite_reference = self.reference_sequences[2]
        expected = {
            "FLY_UP": list(sprite_reference["MOVE_START"]),
            "FLY_LAND": list(sprite_reference["MOVE_STOP"]) + list(sprite_reference["STATIC"]),
        }
        sprite = self.loaded_units[2]
        for group, source_frames in expected.items():
            with self.subTest(group=group, contract="packer alias"):
                self.assertEqual(sprite["seqs"].get(group), source_frames)
            slots = self.generated_sequences.get((2, group))
            self.assertIsNotNone(slots, f"generated tables lack Sprite {group}")
            with self.subTest(group=group, contract="generated source frames"):
                self.assertEqual([sprite["order"][slot] for slot in slots], source_frames)

    def test_movement_sequences_and_timing_tables_match_open(self) -> None:
        # For the three current walkers MOVE_ONE is exactly MOVE_MAIN in the
        # original FRM. Therefore one complete MOVE_MAIN cycle per BFS cell is
        # not an invented substitute for this particular roster.
        for unit_index in (0, 1, 3):
            with self.subTest(unit=UNIT_NAMES[unit_index], contract="one-cell sequence"):
                self.assertEqual(
                    self.reference_sequences[unit_index].get("MOVE_ONE"),
                    self.reference_sequences[unit_index].get("MOVE_MAIN"),
                )
                self.assertEqual(
                    self.loaded_units[unit_index]["seqs"].get("MOVE_MAIN"),
                    self.reference_sequences[unit_index].get("MOVE_ONE"),
                )

        # Open uses moveSpeed / MOVING.animationLength() as the per-frame delay.
        expected_default_ticks = [
            max(1, round(unit["info"]["move_ms"] / len(unit["seqs"]["MOVE_MAIN"]) / self.pack.FRAME_MS))
            for unit in self.loaded_units
        ]
        actual_default_ticks = parse_asm_data_rows(
            self.generated_source, "BattleMoveTickTab", "DEFB"
        )[0]
        self.assertEqual(actual_default_ticks, expected_default_ticks)

        equates = parse_equates(self.generated_source, self.generated_speed_source)
        set_len = resolve_asm_value(equates["BATTLE_SPEED_SET_LEN"], equates)
        # prior + move/action tables + exact idle poll cadence and idle delay in ms
        self.assertEqual(set_len, 5 + 17 * len(self.loaded_units))
        speed_rows = parse_asm_data_rows(
            self.generated_speed_source,
            "GDBattleSpeedSets",
            "DEFB",
            equates=equates,
        )
        self.assertEqual(len(speed_rows), 10)
        for speed, row in enumerate(speed_rows, 1):
            self.assertEqual(len(row), set_len, f"speed {speed} row has stale layout")
            scale = (10 - speed) / 6.0 if speed < 10 else 1.0 / 18.0
            expected = [
                max(
                    1,
                    round(
                        unit["info"]["move_ms"]
                        * scale
                        / len(unit["seqs"]["MOVE_MAIN"])
                        / self.pack.FRAME_MS
                    ),
                )
                for unit in self.loaded_units
            ]
            with self.subTest(speed=speed, contract="move ticks"):
                self.assertEqual(row[1:1 + len(self.loaded_units)], expected)
            with self.subTest(speed=speed, contract="missile delay"):
                self.assertEqual(row[-3], max(1, round(40 * scale / self.pack.FRAME_MS)))
            with self.subTest(speed=speed, contract="idle cadence"):
                idle_ms = int(150 * (28 - speed) / 22.5)
                self.assertEqual(row[-2], max(1, round(idle_ms / self.pack.FRAME_MS)))
                self.assertEqual(row[-1], idle_ms)

    def test_movement_diagonal_tables_match_open_frame_offsets(self) -> None:
        self.assertIn("getCurrentFrameXOffset() ) / 2", self.open_interface)
        self.assertIn("animation.movementProgress() * moveY", self.open_interface)

        self.assertRegex(
            self.open_bin_info,
            r"(?s)Monster::DWARF.*?for \( int & xOffset.*?xOffset \+= 3",
        )
        self.assertRegex(
            self.open_bin_info,
            r"(?s)Monster::ARCHER.*?for \( int & xOffset.*?\+\+xOffset",
        )

        expected_x: list[list[int]] = []
        move_main_index = BIN_ANIMATION_NAMES.index("MOVE_MAIN")
        for unit_index, data in enumerate(self.frm_data):
            frame_count = len(self.reference_sequences[unit_index]["MOVE_MAIN"])
            raw_offsets = list(struct.unpack_from("<16b", data, 5 + move_main_index * 16))[:frame_count]
            if unit_index == 1:  # OpenHMM2 Archer/Ranger correction.
                raw_offsets = [value + 1 for value in raw_offsets]
            elif unit_index == 3:  # OpenHMM2 Dwarf/Battle Dwarf correction.
                raw_offsets = [value + 3 for value in raw_offsets]

            if unit_index == 2:
                row = [0] * 8  # Sprite uses direct flight interpolation.
            else:
                self.assertEqual(frame_count, 8)
                row = [round(cxx_trunc_div(value, 2) * 25.6) for value in raw_offsets]
            expected_x.append(row)

        expected_y = [
            round(int((frame + 0.5) * self.pack.ROW_STEP / 8) * 25.6)
            for frame in range(8)
        ]
        self.assertEqual(
            parse_asm_data_rows(self.generated_speed_source, "GDBattleMoveDiagXTab", "DEFW"),
            expected_x,
            "diagonal X must use OpenHMM2's corrected BIN offset / 2 for every MOVE frame",
        )
        self.assertEqual(
            parse_asm_data_rows(self.generated_speed_source, "GDBattleMoveDiagYTab", "DEFW")[0],
            expected_y,
            "diagonal Y must use OpenHMM2 AnimationSequence::movementProgress midpoint",
        )

    def test_idle_random_delay_is_unset_during_idle_and_rearmed_after_static(self) -> None:
        open_animation = (OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_animation.cpp").read_text(encoding="utf-8")
        open_army = (OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_army.cpp").read_text(encoding="utf-8")
        self.assertIn("timerIsSet = false", open_animation)
        self.assertIn("unit->isIdling()", open_army)
        self.assertIn("unit->checkIdleDelay()", open_army)

        tick = source_block(self.asm_source, "Battle_AnimBgTick", "Battle_DrawUnitsPass")
        joined = "\n".join(canonical_asm(tick))
        self.assertIn("JRNZ,.PLAYING", joined, "IDLE must bypass RandomizedDelay countdown")
        self.assertIn("CALLBATTLE_SETIDLEWAIT", joined, "first STATIC poll must arm a fresh delay")
        chosen = source_block(tick, ".chose", ".playing")
        self.assertNotIn(
            "CALLBATTLE_SETIDLEWAIT",
            "\n".join(canonical_asm(chosen)),
            "Open resets the timer when idle starts; it is not rearmed until a later STATIC poll",
        )

    def test_movement_state_machine_uses_bfs_cells_and_sprite_flight_phases(self) -> None:
        ground = canonical_asm(source_block(self.asm_source, "Battle_StartMove", "Battle_StartFly"))
        for instruction in (
            "CALLBATTLE_COMPUTEREACHABLE",
            "CALLBATTLE_BUILDREACHRANKS",
            "CALLBATTLE_REACHPARENT",
            "LDBATTLECAUTPATH",  # symbolic presence is checked below if instruction spelling changes
        ):
            if instruction == "LDBATTLECAUTPATH":
                self.assertTrue(any("BATTLECAUTPATH" in line for line in ground))
            else:
                self.assertIn(instruction, ground)
        self.assertIn("JPBATTLE_SETUPGROUNDSTEP", ground)

        move_tick = canonical_asm(source_block(self.asm_source, "Battle_MoveTick", "Battle_SelectAttackAnim"))
        reached_store = move_tick.index("LD(HL),C")
        next_step = move_tick.index("JPBATTLE_SETUPGROUNDSTEP")
        self.assertLess(reached_store, next_step, "ground movement must commit each exact BFS cell before the next one")
        for phase in ("LDA,2", "LDA,3"):
            self.assertIn(phase, move_tick)
        self.assertIn("CALLBATTLE_LINECALCSTEPS", move_tick)
        self.assertIn("LDA,(BATTLEMOVEDESTCELL)", move_tick)

        anim = canonical_asm(source_block(self.asm_source, "Battle_CalcAnimSlot", "Battle_SetIdleWait"))
        for group in ("BATTLE_GRP_FLY_UP", "BATTLE_GRP_MOVE_MAIN", "BATTLE_GRP_FLY_LAND"):
            self.assertTrue(any(group in line for line in anim), f"movement renderer never consumes {group}")

    def test_packer_parser_matches_open_reference_and_dwarf_fix(self) -> None:
        for unit_index, unit_name in enumerate(UNIT_NAMES):
            expected = self.reference_sequences[unit_index]
            actual = self.packer_sequences[unit_index]
            for group in FULL_ANIMATION_GROUPS:
                with self.subTest(unit=unit_name, group=group):
                    self.assertEqual(
                        actual.get(group),
                        expected.get(group),
                        f"battle_pack parser diverges from OpenHMM2 for {unit_name} {group}",
                    )

        self.assertRegex(
            self.open_bin_info,
            r"(?s)Monster::DWARF.*?animationFrames\[DEATH\]\.clear\(\).*?frameId\s*=\s*49.*?frameId\s*<=\s*55",
            "local OpenHMM2 Dwarf death correction (49..55) is missing",
        )
        self.assertEqual(
            self.packer_sequences[3].get("DEATH"),
            list(range(49, 56)),
            "Dwarf DEATH must apply OpenHMM2's correction to exact ICN frames 49..55",
        )

    def test_generated_sequence_matrix_is_fresh_and_complete(self) -> None:
        groups = tuple(ast_literal_assignment(self.pack_source, "ANIM_GROUPS"))
        pointer_rows = parse_pointer_rows(self.generated_speed_source)
        self.assertEqual(len(pointer_rows), 4)

        for unit_index, unit_name in enumerate(UNIT_NAMES):
            self.assertEqual(
                len(pointer_rows[unit_index]),
                len(groups),
                f"{unit_name} BattleSeqPtrTab row must have one column per BATTLE_GRP",
            )
            loaded = self.loaded_units[unit_index]
            for group_index, group in enumerate(groups):
                key = (unit_index, group)
                expected_pointer = f"GDBATTLESEQ{unit_index}_{group}" if group in loaded["seqs"] else "0"
                with self.subTest(unit=unit_name, group=group, contract="pointer"):
                    self.assertEqual(pointer_rows[unit_index][group_index], expected_pointer)
                if group not in loaded["seqs"]:
                    self.assertNotIn(key, self.generated_sequences)
                    continue
                expected_slots = [loaded["slot"][frame] for frame in loaded["seqs"][group]]
                with self.subTest(unit=unit_name, group=group, contract="frames"):
                    self.assertEqual(
                        self.generated_sequences.get(key),
                        expected_slots,
                        f"generated sequence for {unit_name} {group} is absent or stale",
                    )

    def test_generated_dwarf_death_is_exact_49_through_55(self) -> None:
        self.assertEqual(
            self.reference_sequences[3]["DEATH"],
            list(range(49, 56)),
            "independent OpenHMM2 Dwarf death reference is wrong",
        )
        dwarf = self.loaded_units[3]
        self.assertIn("DEATH", dwarf["seqs"], "Dwarf DEATH must be resident/streamed, not STATIC fallback")
        slots = self.generated_sequences.get((3, "DEATH"))
        self.assertIsNotNone(slots, "generated tables lack GDBattleSeq3_DEATH")
        source_frames = [dwarf["order"][slot] for slot in slots]
        self.assertEqual(
            source_frames,
            list(range(49, 56)),
            "generated Dwarf death must map to exact corrected source frames 49..55",
        )

    def test_projectile_tables_match_open_start_render_and_end_geometry(self) -> None:
        self.assertIn("getProjectileID( angle )", self.open_interface)
        self.assertIn("endPosShift.x = reverse ? ( missile.width() / 2 ) : -( missile.width() / 2 )", self.open_interface)
        self.assertIn("endPosShift.y = ( startPos.y > endPos.y ) ? ( missile.height() / 2 ) : -( missile.height() / 2 )", self.open_interface)
        self.assertRegex(
            self.open_bin_info,
            r"(?s)Monster::ARCHER.*?projectileOffset\[0\]\.x -= 30.*?"
            r"projectileOffset\[1\]\.x -= 46.*?projectileOffset\[2\]\.y -= 40",
        )

        missile = self.pack.read_icn(self.pack.agg_entry(self.agg, self.agg_entries, "ARCH_MSL.ICN"))[:9]
        src_rows = parse_asm_data_rows(self.generated_speed_source, "GDBattleArrowSrcTab", "DEFB")
        render_rows = parse_asm_data_rows(self.generated_speed_source, "GDBattleArrowRenderOfsTab", "DEFW")
        half_rows = parse_asm_data_rows(self.generated_speed_source, "GDBattleArrowHalfTab", "DEFW")
        self.assertEqual((len(src_rows), len(render_rows), len(half_rows)), (18, 18, 18))

        expected_sizes: list[tuple[int, int]] = []
        expected_render: list[list[int]] = []
        expected_half: list[list[int]] = []
        for frame, (header, _encoded) in enumerate(missile):
            expected_size = (round(header["w"] * 1.6), round(header["h"] * 1.6))
            for side in range(2):
                expected_sizes.append(expected_size)
                render_x = -header["w"] - header.get("ox", 0) if side else header.get("ox", 0)
                render_y = (
                    -header["h"] - header.get("oy", 0)
                    if frame < 4  # exactly the positive-angle projectile frames
                    else header.get("oy", 0)
                )
                expected_render.append([round(render_x * 25.6), round(render_y * 25.6)])
                expected_half.append([
                    round((header["w"] // 2) * 25.6),
                    round((header["h"] // 2) * 25.6),
                ])

        self.assertEqual([(row[3], row[4]) for row in src_rows], expected_sizes)
        self.assertEqual(render_rows, expected_render)
        self.assertEqual(half_rows, expected_half)

        raw_archer = self.frm_data[1]
        raw_offsets = [
            (struct.unpack_from("<h", raw_archer, 174 + index * 4)[0],
             struct.unpack_from("<h", raw_archer, 176 + index * 4)[0])
            for index in range(3)
        ]
        corrections = ((-30, 5), (-46, -5), (-30, -40))
        expected_offsets = [
            (raw_x + corr_x, raw_y + corr_y)
            for (raw_x, raw_y), (corr_x, corr_y) in zip(raw_offsets, corrections)
        ]
        self.assertEqual(self.loaded_units[1]["info"]["projectile_offsets"], expected_offsets)
        self.assertEqual(
            parse_asm_data_rows(self.generated_source, "BattleArcherMissileOfsTab", "DEFW"),
            [[round(x * 25.6), round(y * 25.6)] for x, y in expected_offsets],
        )

        expected_target_y = []
        for unit in self.loaded_units:
            static_frame = unit["seqs"]["STATIC"][0]
            sprite_y = unit["frames"][static_frame][5]
            expected_target_y.append(round((-1 + cxx_trunc_div(sprite_y, 2)) * 25.6))
        self.assertEqual(
            parse_asm_data_rows(self.generated_source, "BattleTargetCenterYTab", "DEFW")[0],
            expected_target_y,
        )

    def test_projectile_angle_classifier_matches_open_for_every_cell_pair(self) -> None:
        self.assertRegex(
            self.open_bin_info,
            r"(?s)getProjectileID.*?angles\[id\] \+ angles\[id \+ 1\].*?/ 2\.0",
        )
        self.assertIn("angle >= 25.0", self.open_interface)
        self.assertIn("angle <= -25.0", self.open_interface)
        self.assertIn("angle = 0", self.open_interface)

        shot = canonical_asm(source_block(self.asm_source, "Battle_SelectShotAngle", "Battle_ArrowCmpMul"))
        compare_pairs: list[tuple[int, int]] = []
        for index, line in enumerate(shot):
            if line != "CALLBATTLE_ARROWCMPMUL":
                continue
            self.assertGreaterEqual(index, 2)
            left = re.fullmatch(r"LDA,(-?\d+)", shot[index - 2])
            right = re.fullmatch(r"LDC,(-?\d+)", shot[index - 1])
            self.assertIsNotNone(left, "angle comparator must load an auditable left coefficient")
            self.assertIsNotNone(right, "angle comparator must load an auditable right coefficient")
            compare_pairs.append((int(left.group(1)), int(right.group(1))))
        self.assertEqual(compare_pairs, [(15, 7), (7, 17), (25, 18), (29, 12), (6, 1)])

        angles = self.loaded_units[1]["info"]["projectile_angles"]
        self.assertEqual(len(angles), 9)
        self.assertTrue(all(left > right for left, right in zip(angles, angles[1:])))
        front_offset = self.loaded_units[1]["info"]["projectile_offsets"][1]
        self.assertEqual(front_offset, (16, -52))
        probe_dx, probe_dy = round(front_offset[0] * 25.6), round(front_offset[1] * 25.6)

        target_center_offsets = []
        for unit in self.loaded_units:
            static_frame = unit["seqs"]["STATIC"][0]
            target_center_offsets.append(-1 + cxx_trunc_div(unit["frames"][static_frame][5], 2))

        def open_angle(start_x: int, start_y: int, target_x: int, target_y: int) -> float:
            dx = target_x - start_x
            dy = target_y - start_y
            angle = math.degrees(math.atan2(-dy, dx))
            if dx < 0:
                angle = 180 - angle if dy <= 0 else -angle - 180
            return angle

        def open_projectile_id(angle: float) -> int:
            for frame in range(len(angles) - 1):
                if angle >= (angles[frame] + angles[frame + 1]) / 2.0:
                    return frame
            return len(angles) - 1

        mismatches = []
        direction_mismatches = []
        direction_pair, *frame_pairs = compare_pairs
        for attacker_cell in range(99):
            attacker_row = attacker_cell // self.pack.WIDTH_IN_CELLS
            attacker_x, attacker_y = self.pack.cell_pos(attacker_cell)
            attacker_x += self.pack.CELL_W // 2
            attacker_y += self.pack.CELL_H + self.pack.CELL_Y_OFFSET
            start_x = round(attacker_x * 25.6) + probe_dx
            start_y = round(attacker_y * 25.6) + probe_dy

            for target_cell in range(99):
                if target_cell == attacker_cell:
                    continue
                target_row = target_cell // self.pack.WIDTH_IN_CELLS
                target_x, target_y = self.pack.cell_pos(target_cell)
                target_x += self.pack.CELL_W // 2
                target_y += self.pack.CELL_H + self.pack.CELL_Y_OFFSET
                for target_type, center_y in enumerate(target_center_offsets):
                    if attacker_row == target_row:
                        reference_frame = 4
                        reference_direction = 1
                    else:
                        angle = open_angle(
                            attacker_x + front_offset[0],
                            attacker_y + front_offset[1],
                            target_x,
                            target_y + center_y,
                        )
                        reference_frame = open_projectile_id(angle)
                        reference_direction = 0 if angle >= 25.0 else 2 if angle <= -25.0 else 1

                    end_x = round(target_x * 25.6)
                    end_y = round(target_y * 25.6) + round(center_y * 25.6)
                    abs_x = abs(end_x - start_x)
                    signed_y = end_y - start_y
                    abs_y = abs(signed_y)
                    below = signed_y >= 0

                    steep = direction_pair[0] * abs_y >= direction_pair[1] * abs_x
                    actual_direction = (2 if below else 0) if steep else 1
                    if attacker_row == target_row:
                        actual_direction = 1

                    if attacker_row == target_row:
                        actual_frame = 4
                    else:
                        actual_frame = 4
                        for frame, (left, right) in enumerate(frame_pairs):
                            if left * abs_y >= right * abs_x:
                                actual_frame = frame
                                break
                        if below:
                            actual_frame = 8 - actual_frame

                    case = (attacker_cell, target_cell, target_type, reference_frame, actual_frame)
                    if actual_frame != reference_frame and len(mismatches) < 12:
                        mismatches.append(case)
                    if actual_direction != reference_direction and len(direction_mismatches) < 12:
                        direction_mismatches.append(
                            (attacker_cell, target_cell, target_type, reference_direction, actual_direction)
                        )

        self.assertFalse(mismatches, f"9-angle classifier differs from OpenHMM2: {mismatches}")
        self.assertFalse(
            direction_mismatches,
            f"TOP/FRONT/BOTTOM shoot direction differs from OpenHMM2: {direction_mismatches}",
        )

    def test_projectile_pipeline_uses_corrected_start_shifted_end_and_exact_endpoint(self) -> None:
        self.assertIn("getLinePoints( startPos, endPos + endPosShift", self.open_interface)
        self.assertIn("std::max<int32_t>( missile.width(), 25 )", self.open_interface)
        self.assertRegex(
            self.open_interface,
            r"(?s)monsterID != Monster::TROLL.*?\+\+pnt",
            "OpenHMM2 must still skip the first Archer projectile point",
        )
        self.assertIn("( dist + step / 2 ) / step", self.open_math)

        start = canonical_asm(source_block(self.asm_source, "Battle_StartArrow", "Battle_ArrowCalcSteps"))
        ordered_symbols = (
            "BATTLEARchERMISSILEOFSTAB",
            "BATTLETARGETCENTERYTAB",
            "BATTLEARROWHALFTAB",
            "BATTLEARROWRENDEROFSTAB",
        )
        positions = []
        for symbol in ordered_symbols:
            normalized = symbol.upper()
            positions.append(next(index for index, line in enumerate(start) if normalized in line))
        self.assertEqual(positions, sorted(positions), "projectile start/end geometry is applied out of OpenHMM2 order")
        self.assertIn("CALLBATTLE_NEG16", start, "reflected Archer must negate corrected X start offset")
        self.assertIn("CALLBATTLE_ARROWCALCSTEPS", start)
        self.assertIn("CALLBATTLE_ARROWADVANCE", start, "Archer must skip the first line point")

        calc = canonical_asm(source_block(self.asm_source, "Battle_ArrowCalcSteps", "Battle_ArrowAdvance"))
        self.assertIn("CP40", calc, "physical projectile step must clamp to logical 25px ×1.6")
        self.assertIn("LDA,40", calc)
        self.assertTrue(any("BATTLEARROWDISTSQ" in line for line in calc))

        advance = canonical_asm(source_block(self.asm_source, "Battle_ArrowAdvance", "Battle_ArrowTickStep"))
        endpoint = (
            "LDHL,(BATTLEARROWENDX)",
            "LD(BATTLEARROWCURX),HL",
            "LDHL,(BATTLEARROWENDY)",
            "LD(BATTLEARROWCURY),HL",
        )
        endpoint_positions = [advance.index(instruction) for instruction in endpoint]
        self.assertEqual(endpoint_positions, sorted(endpoint_positions))

    def test_line_dda_distributes_every_signed_remainder_exactly(self) -> None:
        init = canonical_asm(source_block(self.asm_source, "Battle_LineInitDDA", "Battle_LineAdvanceDDA"))
        advance = canonical_asm(source_block(self.asm_source, "Battle_LineAdvanceDDA", "Battle_FlyNextSegment"))

        self.assertEqual(init.count("CALLBATTLE_DIV16BY8"), 2, "each DDA axis needs quotient and remainder")
        for symbol in ("BATTLELINEREMX", "BATTLELINEREMY"):
            with self.subTest(state=symbol):
                self.assertIn(f"LD({symbol}),A", init)
                self.assertIn(f"LDA,({symbol})", advance)
        for symbol in ("BATTLELINEERRX", "BATTLELINEERRY"):
            with self.subTest(state=symbol):
                self.assertIn(f"LD({symbol}),A", init)
                self.assertIn(f"LD({symbol}),A", advance)
        self.assertIn("LD(BATTLELINESIGNS),A", init)

        # A negative delta must start at steps-1 so the first correction models
        # floor(delta / steps), rather than C/Z80 truncation toward zero.
        self.assertGreaterEqual(init.count("DECA"), 2)
        self.assertGreaterEqual(init.count("CALLBATTLE_NEG16"), 2)

        axis_specs = (
            ("X", "BATTLELINEERRX", "BATTLELINEREMX", "BATTLEARROWCURX", "BATTLEARROWSTEPX", "BIT0,A"),
            ("Y", "BATTLELINEERRY", "BATTLELINEREMY", "BATTLEARROWCURY", "BATTLEARROWSTEPY", "BIT1,A"),
        )
        for axis, error, remainder, current, quotient, sign_test in axis_specs:
            with self.subTest(axis=axis):
                start = advance.index(f"LDHL,({current})")
                stop = len(advance)
                if axis == "X":
                    stop = advance.index("LDHL,(BATTLEARROWCURY)", start + 1)
                block = advance[start:stop]
                self.assertIn(f"LDDE,({quotient})", block)
                self.assertIn("ADDHL,DE", block)
                self.assertIn(f"LDA,({error})", block)
                self.assertIn(f"LDA,({remainder})", block)
                self.assertIn("ADDA,C", block)
                self.assertIn("LDA,(BATTLEARROWSTEPS)", block)
                self.assertIn("CPE", block)
                self.assertIn("SUBE", block)
                self.assertIn(sign_test, block)
                self.assertIn("INCHL", block)
                self.assertIn("DECHL", block)
                self.assertLess(block.index(f"LD({error}),A"), block.index(f"LD({current}),HL"))

        # Exhaust every possible remainder for every legal 8-bit step count.
        # This is the mathematical result of the exact Z80 source invariants
        # above, including the deliberately asymmetric negative error seed.
        for steps in range(1, 128):
            for remainder in range(steps):
                magnitude = steps * 3 + remainder
                for delta in (magnitude, -magnitude):
                    quotient = magnitude // steps
                    quotient = -quotient if delta < 0 else quotient
                    error = steps - 1 if delta < 0 else 0
                    current = 0
                    corrections = 0
                    actual = []
                    for _index in range(1, steps + 1):
                        current += quotient
                        error += remainder
                        if error >= steps:
                            error -= steps
                            current += -1 if delta < 0 else 1
                            corrections += 1
                        actual.append(current)

                    expected = [math.floor(delta * index / steps) for index in range(1, steps + 1)]
                    self.assertEqual(actual, expected, (steps, remainder, delta))
                    self.assertEqual(corrections, remainder, (steps, remainder, delta))
                    self.assertEqual(actual[-1], delta)

    def test_no_predeath_corpse_frame(self) -> None:
        # Open switches the dead target to KILL before the animation render loop.
        open_kill = self.open_interface.index("unit->SwitchAnimation( Monster_Info::KILL )")
        open_loop = self.open_interface.index("while ( le.HandleEvents", open_kill)
        self.assertLess(open_kill, open_loop)

        dead_block = source_block(self.asm_source, ".tdead", "Battle_Retaliate")
        dead_lines = canonical_asm(dead_block)
        render = source_block(self.asm_source, "Battle_DrawUnitsPass")
        render_start = render.index(".uloop:")
        corpse_start = render.index(".corpse:", render_start)
        before_corpse = canonical_asm(render[render_start:corpse_start])

        # Two valid implementations are accepted:
        #  A) count remains nonzero until death animation starts; or
        #  B) count is zero, but the pending victim is rendered as live/wince.
        writes_zero_count = "LD(HL),0" in dead_lines
        pending_guard = (
            "LDA,(BATTLEDEATHPEND)" in before_corpse
            and "LDA,(BATTLERENDERIDX)" in before_corpse
            and any("BATTLEDEATHUNIT" in line for line in before_corpse)
            and any(line in ("JR.ALIVE", "JR.DRAW_ANIM", "JP.DRAW_ANIM") for line in before_corpse)
        )
        self.assertTrue(
            not writes_zero_count or pending_guard,
            "a lethal hit writes count=0 before DEATH starts, so renderer flashes the final corpse; "
            "defer count=0 or guard BattleDeathPend victim before .corpse",
        )

    def test_local_openhmm2_retaliation_is_a_second_battle_process(self) -> None:
        self.assertRegex(
            self.open_action,
            r"(?s)BattleProcess\(\s*\*attacker,\s*\*defender.*?BattleProcess\(\s*\*defender,\s*\*attacker\s*\)",
            "local OpenHMM2 retaliation is no longer a complete second BattleProcess",
        )
        self.assertIn("RedrawActionAttackPart1", self.open_action)
        self.assertIn("RedrawActionAttackPart2", self.open_action)

    def test_attack_reaction_barrier_matches_open_order(self) -> None:
        # Open: main attack animation, apply HP/count, then END and target
        # wince/death together; only the completed BattleProcess may retaliate.
        self.assertRegex(
            self.open_action,
            r"(?s)RedrawActionAttackPart1\(.*?TargetsApplyDamage\(.*?RedrawActionAttackPart2\(",
        )
        self.assertRegex(
            self.open_interface,
            r"(?s)post attack animation.*?SwitchAnimation\( attackStart \).*?"
            r"_redrawActionWincesKills\(.*?RedrawTroopDefaultDelay\( attacker \)",
        )
        self.assertRegex(
            self.open_action,
            r"(?s)BattleProcess\( \*attacker, \*defender.*?defender->isValid\(\).*?"
            r"BattleProcess\( \*defender, \*attacker \)",
        )

        attack = canonical_asm(source_block(self.asm_source, "Battle_Attack", "Battle_Retaliate"))
        self.assertNotIn("JPBATTLE_SETEVENT", attack, "damage line must wait for END+reaction")
        self.assertNotIn("CALLBATTLE_SETEVENT", attack, "damage line must wait for END+reaction")
        self.assertIn("LD(BATTLEWINCEACTIVE),A", attack)
        self.assertIn("JPBATTLE_STARTDEATH", attack, "lethal hit must start DEATH at main->END contact")
        self.assertIn("LD(BATTLEDEATHACTIVE),A", attack)

        tick = canonical_asm(source_block(self.asm_source, "Battle_AtkTick", "Battle_AttackBarrier"))
        state_check = tick.index("LDA,(BATTLEATKACTIVE)")
        self.assertEqual(tick[state_check + 1:state_check + 3], ["CP2", "JPZ,BATTLE_ATTACKBARRIER"])
        state_two = next(
            index
            for index in range(len(tick) - 2)
            if tick[index:index + 3]
            == ["LDA,2", "LD(BATTLEATKACTIVE),A", "JPBATTLE_ATTACKBARRIER"]
        )
        self.assertGreater(state_two, state_check)

        barrier = canonical_asm(source_block(self.asm_source, "Battle_AttackBarrier", "Battle_DeathTick"))
        wince = barrier.index("LDA,(BATTLEWINCEACTIVE)")
        death = barrier.index("LDA,(BATTLEDEATHACTIVE)")
        event = barrier.index("CALLBATTLE_SETEVENT")
        clear = barrier.index("LD(BATTLEATKACTIVE),A")
        retaliation = barrier.index("CALLBATTLE_RETALIATE")
        first_end_turn = barrier.index("JPBATTLE_ENDTURN")
        swap = barrier.index("CALLBATTLE_SWAPCOMBATANTS")
        last_end_turn = len(barrier) - 1 - barrier[::-1].index("JPBATTLE_ENDTURN")
        self.assertLess(wince, death)
        self.assertLess(death, event)
        self.assertLess(event, clear)
        self.assertLess(clear, retaliation, "AtkActive=2 must be cleared before probing retaliation")
        self.assertLess(retaliation, first_end_turn)
        self.assertLess(swap, last_end_turn)
        self.assertIn("RETNZ", barrier[wince:wince + 5])
        self.assertIn("RETNZ", barrier[death:death + 5])

        background = canonical_asm(source_block(self.asm_source, "Battle_AnimBgTick", "Battle_DrawUnitsPass"))
        self.assertIn("CALLNZ,BATTLE_DEATHANIMTICK", background)
        self.assertIn("LDA,(BATTLEWINCEACTIVE)", background)
        death_tick = canonical_asm(source_block(self.asm_source, "Battle_DeathAnimTick"))
        self.assertNotIn("JPBATTLE_ENDTURN", death_tick)
        self.assertNotIn("CALLBATTLE_ENDTURN", death_tick)
        self.assertIn("LD(BATTLEDEATHACTIVE),A", death_tick)

        render_state = canonical_asm(source_block(self.asm_source, "Battle_CalcAnimSlot", "Battle_SetIdleWait"))
        active = render_state.index("LDA,(BATTLEATKACTIVE)")
        self.assertIn("CP2", render_state[active:active + 6])
        self.assertTrue(
            any("BATTLE_GRP_STATIC" in line for line in render_state[active:active + 15]),
            "attacker must return to STATIC while the reaction barrier waits",
        )

    def test_retaliation_has_explicit_queued_and_active_phases(self) -> None:
        declarations = set(
            match.group(1).upper()
            for match in re.finditer(
                r"(?mi)^\s*(Battle[A-Za-z0-9_]*Retal[A-Za-z0-9_]*)\s*:\s*DEFB",
                self.asm_source,
            )
        )
        pending = {name for name in declarations if "PEND" in name or "QUEUE" in name}
        active = {name for name in declarations if "ACTIVE" in name}
        phase_vars = {name for name in declarations if "PHASE" in name}
        phase_constants = set(
            match.group(1).upper()
            for match in re.finditer(
                r"(?mi)^\s*(BATTLE_RETAL[A-Za-z0-9_]*PHASE[A-Za-z0-9_]*)\s+EQU\b",
                self.asm_source,
            )
        )
        asm_lines = canonical_asm(self.asm_source)

        def phase_is_written_both_ways(marker: str) -> bool:
            store = f"LD({marker}),A"
            set_one = any(
                asm_lines[index] == "LDA,1" and store in asm_lines[index + 1:index + 4]
                for index in range(len(asm_lines))
            )
            clear = any(
                asm_lines[index] == "XORA" and store in asm_lines[index + 1:index + 4]
                for index in range(len(asm_lines))
            )
            return set_one and clear

        phase_state_contract = bool(phase_vars) and (
            len(phase_constants) >= 2 or any(phase_is_written_both_ways(marker) for marker in phase_vars)
        )
        explicit_contract = bool(pending and active) or phase_state_contract
        self.assertTrue(
            explicit_contract,
            "retaliation needs auditable queued/active markers (Pend+Active or a multi-value RetaliationPhase)",
        )
        for marker in pending | active | phase_vars:
            with self.subTest(marker=marker):
                self.assertGreaterEqual(
                    self.asm_source.upper().count(marker),
                    2,
                    f"retaliation marker {marker} is declared but never consumed",
                )

    def test_retaliation_queues_attack_animation_instead_of_direct_damage(self) -> None:
        retaliation = canonical_asm(source_block(self.asm_source, "Battle_Retaliate", "Battle_SetEvent"))
        self.assertNotIn(
            "CALLBATTLE_ATTACK",
            retaliation,
            "Battle_Retaliate must not apply invisible direct damage",
        )
        self.assertTrue(
            any(
                re.match(r"(?:CALL|JP)BATTLE_START(?:ATTACK|RETALIAT)", line)
                for line in retaliation
            ),
            "Battle_Retaliate must queue/start a visible attack animation phase",
        )

    def test_top_event_and_bottom_hover_status_render_independently(self) -> None:
        self.assertRegex(self.asm_source, r"(?mi)^\s*BattleEvtActive\s*:\s*DEFB")
        self.assertRegex(self.asm_source, r"(?mi)^\s*BattleStatusMsg\s*:\s*DEFB")
        render_lines = canonical_asm(source_block(self.asm_source, "Render_Battle", "Battle_RenderCursor"))

        explicit_helpers = (
            "CALLBATTLE_RENDERTOPSTATUS" in render_lines
            and "CALLBATTLE_RENDERBOTTOMSTATUS" in render_lines
        )
        if explicit_helpers:
            top_index = render_lines.index("CALLBATTLE_RENDERTOPSTATUS")
            bottom_index = render_lines.index("CALLBATTLE_RENDERBOTTOMSTATUS")
            self.assertLess(top_index, bottom_index)
            bridge = render_lines[top_index + 1:bottom_index]
            self.assertFalse(
                any(line.startswith(("JR", "JP", "RET")) for line in bridge),
                "top status helper must fall through to the independent bottom status helper",
            )
            return

        self.assertIn("CALLBATTLE_RENDEREVENTLINE", render_lines)
        self.assertIn("CALLBATTLE_RENDERMOVELINE", render_lines)
        self.assertTrue(
            any(
                line in render_lines
                for line in ("CALLBATTLE_RENDERFIELDSTATUS", "CALLBATTLE_RENDERSHOOTSTATUS")
            ),
            "bottom hover/status renderer is absent",
        )
        for call in ("CALLBATTLE_RENDERMOVELINE", "CALLBATTLE_RENDEREVENTLINE"):
            index = render_lines.index(call)
            next_instruction = index + 1
            while next_instruction < len(render_lines) and render_lines[next_instruction].endswith(":"):
                next_instruction += 1
            self.assertNotIn(
                render_lines[next_instruction],
                ("JR.NO_STATUS", "JP.NO_STATUS", "RET"),
                f"{call} currently suppresses the lower hover/status line; top and bottom must render independently",
            )


if __name__ == "__main__":
    print("Static OpenHMM2 battle-UI reference; no Unreal and no Z80 emulation.")
    unittest.main(verbosity=2)
