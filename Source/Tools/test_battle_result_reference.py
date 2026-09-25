#!/usr/bin/env python3
"""Static OpenHMM2 battle-result regression contract.

The test compares the local OpenHMM2 implementation with the production Z80 /
FT812 sources.  It reads source and generated metadata only: Unreal is never
started and no Z80 emulator is used.

Run from any directory:

    python Source/Tools/test_battle_result_reference.py

Production-facing tests intentionally fail while a result-dialog contract is
missing.  Fade is audited only after production exposes fade symbols.  Result
music remains an explicit resource-blocked skip until the real Battle Won and
Battle Lost assets are supplied; a scenario-victory track is not a substitute.
"""

from __future__ import annotations

import ast
from pathlib import Path
import re
import unittest


SOURCE_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SOURCE_ROOT.parent
OPEN_ROOT = PROJECT_ROOT.parent / "OpenHMM2"

BATTLE_ASM_PATH = SOURCE_ROOT / "ASM" / "battle.asm"
GENERATED_BATTLE_PATH = SOURCE_ROOT / "ASM" / "generated_battle.inc"
GENERATED_BATTLE_SPEED_PATH = SOURCE_ROOT / "ASM" / "generated_battle_speed.inc"
BATTLE_PACK_PATH = SOURCE_ROOT / "Tools" / "battle_pack.py"

OPEN_DIALOGS_PATH = OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_dialogs.cpp"
OPEN_BATTLE_MAIN_PATH = OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_main.cpp"
OPEN_INTERFACE_PATH = OPEN_ROOT / "src" / "fheroes2" / "battle" / "battle_interface.cpp"
OPEN_ARMY_UI_PATH = OPEN_ROOT / "src" / "fheroes2" / "army" / "army_ui_helper.cpp"
OPEN_UI_TOOL_PATH = OPEN_ROOT / "src" / "fheroes2" / "gui" / "ui_tool.cpp"
OPEN_HOTKEYS_H_PATH = OPEN_ROOT / "src" / "fheroes2" / "game" / "game_hotkeys.h"
OPEN_HOTKEYS_CPP_PATH = OPEN_ROOT / "src" / "fheroes2" / "game" / "game_hotkeys.cpp"
OPEN_LOCALEVENT_PATH = OPEN_ROOT / "src" / "engine" / "localevent.cpp"


def read_required(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"required local reference is missing: {path}")
    return path.read_text(encoding="utf-8")


def canonical_asm(source: str) -> list[str]:
    """Return comment-free, whitespace-free ASM statements and labels."""

    result: list[str] = []
    for raw_line in source.splitlines():
        code = raw_line.split(";", 1)[0].strip()
        if not code:
            continue
        line = re.sub(r"\s+", "", code).upper()
        # sjasmplus permits the first instruction on a label line.  Split it so
        # ordering checks observe both control-flow items.
        match = re.match(r"^([.A-Z_][.A-Z0-9_]*:)(.+)$", line)
        if match:
            result.extend((match.group(1), match.group(2)))
        else:
            result.append(line)
    return result


def source_block(source: str, start_label: str, end_label: str | None = None) -> str:
    """Extract one global ASM routine without relying on line numbers."""

    start_match = re.search(rf"(?mi)^\s*{re.escape(start_label)}\s*:\s*", source)
    if start_match is None:
        raise AssertionError(f"ASM label {start_label}: is absent")
    start = start_match.start()

    if end_label is not None:
        end_match = re.search(
            rf"(?mi)^\s*{re.escape(end_label)}\s*:\s*", source[start_match.end():]
        )
        if end_match is None:
            raise AssertionError(f"ASM end label {end_label}: is absent")
        return source[start:start_match.end() + end_match.start()]

    next_global = re.search(
        r"(?m)^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*", source[start_match.end():]
    )
    end = len(source) if next_global is None else start_match.end() + next_global.start()
    return source[start:end]


def local_block(source: str, start_label: str, end_label: str | None = None) -> str:
    """Extract a local-label region from an already bounded global routine."""

    start_match = re.search(rf"(?mi)^\s*{re.escape(start_label)}\s*:\s*", source)
    if start_match is None:
        raise AssertionError(f"local ASM label {start_label}: is absent")
    start = start_match.start()
    if end_label is None:
        return source[start:]
    end_match = re.search(
        rf"(?mi)^\s*{re.escape(end_label)}\s*:\s*", source[start_match.end():]
    )
    if end_match is None:
        raise AssertionError(f"local ASM end label {end_label}: is absent")
    return source[start:start_match.end() + end_match.start()]


def ordered_positions(lines: list[str], tokens: tuple[str, ...]) -> list[int]:
    """Find canonical tokens in order, allowing unrelated instructions between."""

    positions: list[int] = []
    cursor = 0
    for raw_token in tokens:
        token = re.sub(r"\s+", "", raw_token).upper()
        for index in range(cursor, len(lines)):
            if token in lines[index]:
                positions.append(index)
                cursor = index + 1
                break
        else:
            raise AssertionError(
                f"ordered ASM token {raw_token!r} is absent after item {len(positions)}"
            )
    return positions


def assignment_expression(source: str, function_name: str, variable_name: str) -> str:
    """Return a normalized Python expression assigned inside one function."""

    tree = ast.parse(source)
    functions = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function_name
    ]
    if len(functions) != 1:
        raise AssertionError(f"expected one {function_name}(), found {len(functions)}")

    for node in ast.walk(functions[0]):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if any(isinstance(target, ast.Name) and target.id == variable_name for target in targets):
            return re.sub(r"\s+", "", ast.unparse(node.value))
    raise AssertionError(f"{variable_name} assignment is absent from {function_name}()")


def global_labels(source: str, pattern: str) -> list[str]:
    regex = re.compile(pattern, re.IGNORECASE)
    return [
        match.group(1)
        for match in re.finditer(r"(?m)^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*", source)
        if regex.search(match.group(1))
    ]


def parse_equates(*sources: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for source in sources:
        for match in re.finditer(
            r"(?mi)^\s*([A-Za-z_][A-Za-z0-9_]*)\s+EQU\s+([^;\r\n]+)", source
        ):
            result[match.group(1).upper()] = match.group(2).strip()
    return result


def resolve_equate(
    expression: str,
    equates: dict[str, str],
    seen: frozenset[str] = frozenset(),
) -> int:
    """Resolve the integer-only EQU expressions used by result metadata."""

    expr = expression.strip().upper()
    expr = re.sub(r"#([0-9A-F]+)", r"0X\1", expr)
    expr = re.sub(r"%([01]+)", r"0B\1", expr)

    def replace_symbol(match: re.Match[str]) -> str:
        symbol = match.group(0).upper()
        if symbol not in equates:
            raise ValueError(f"unknown EQU symbol {symbol}")
        if symbol in seen:
            raise ValueError(f"recursive EQU symbol {symbol}")
        return str(resolve_equate(equates[symbol], equates, seen | {symbol}))

    expr = re.sub(r"\b[A-Z_][A-Z0-9_]*\b", replace_symbol, expr)
    if not re.fullmatch(r"[0-9A-FXOB()+\-*/%<>&|~\s]+", expr):
        raise ValueError(f"unsupported EQU expression {expression!r}")
    return int(eval(expr, {"__builtins__": {}}, {}))


def numeric_data_values(source: str, label: str, equates: dict[str, str]) -> list[int]:
    values: list[int] = []
    for match in re.finditer(
        r"(?mi)^\s*(?:DEFB|DEFW)\s+([^;\r\n]+)", source_block(source, label)
    ):
        for token in match.group(1).split(","):
            try:
                values.append(resolve_equate(token, equates))
            except ValueError:
                # Pointer-bearing metadata may sit next to numeric geometry.
                # Ignore only that token; literal geometry remains auditable.
                continue
    return values


def contains_subsequence(values: list[int], expected: tuple[int, ...]) -> bool:
    width = len(expected)
    return any(tuple(values[index:index + width]) == expected for index in range(len(values) - width + 1))


def scaled_vertex(values: tuple[int, ...], *, rounded: bool) -> tuple[int, ...]:
    if rounded:
        return tuple(round(value * 25.6) for value in values)
    return tuple(value * 256 // 10 for value in values)


class BattleResultReferenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.asm = read_required(BATTLE_ASM_PATH)
        cls.generated = read_required(GENERATED_BATTLE_PATH)
        cls.generated_speed = read_required(GENERATED_BATTLE_SPEED_PATH)
        cls.pack = read_required(BATTLE_PACK_PATH)

        cls.open_dialogs = read_required(OPEN_DIALOGS_PATH)
        cls.open_battle_main = read_required(OPEN_BATTLE_MAIN_PATH)
        cls.open_interface = read_required(OPEN_INTERFACE_PATH)
        cls.open_army_ui = read_required(OPEN_ARMY_UI_PATH)
        cls.open_ui_tool = read_required(OPEN_UI_TOOL_PATH)
        cls.open_hotkeys_h = read_required(OPEN_HOTKEYS_H_PATH)
        cls.open_hotkeys_cpp = read_required(OPEN_HOTKEYS_CPP_PATH)
        cls.open_localevent = read_required(OPEN_LOCALEVENT_PATH)

    def test_open_result_input_hotkeys_and_okay_help_are_the_authority(self) -> None:
        dialogs = self.open_dialogs
        self.assertIn(
            "buttonOk.drawOnState( le.isMouseLeftButtonPressedAndHeldInArea( buttonOk.area() ) )",
            dialogs,
        )
        self.assertRegex(
            dialogs,
            r"Game::HotKeyCloseWindow\(\)\s*\|\|\s*le\.MouseClickLeft\(\s*buttonOk\.area\(\)\s*\)",
        )
        self.assertIn("le.isMouseRightButtonPressedInArea( buttonOk.area() )", dialogs)
        self.assertIn('_( "Okay" )', dialogs)
        self.assertIn('_( "Click to leave the battle results." )', dialogs)

        # MouseClickLeft(area) is a genuine capture: both original press and
        # release coordinates must be inside the same button rectangle.
        self.assertRegex(
            self.open_localevent,
            r"(?s)bool\s+LocalEvent::MouseClickLeft\(\s*const\s+fheroes2::Rect\s*&\s*area\s*\).*?"
            r"area\s*&\s*_mousePressLeftPos.*?area\s*&\s*_mouseReleaseLeftPos",
        )
        self.assertIn(
            "HotKeyPressEvent( HotKeyEvent::DEFAULT_CANCEL ) || HotKeyPressEvent( HotKeyEvent::DEFAULT_OKAY )",
            self.open_hotkeys_h,
        )
        self.assertRegex(
            self.open_hotkeys_cpp,
            r"DEFAULT_OKAY[^;]+KEY_ENTER",
        )
        self.assertRegex(
            self.open_hotkeys_cpp,
            r"DEFAULT_CANCEL[^;]+KEY_ESCAPE",
        )

    def test_open_fade_and_final_arena_reference_are_exact(self) -> None:
        self.assertRegex(
            self.open_battle_main,
            r"(?s)arena\.FadeArena\(\s*clearMessageLog\s*\).*?arena\.DialogBattleSummary",
        )
        fade_arena = re.search(
            r"(?s)void\s+Battle::Interface::FadeArena\s*\([^)]*\)\s*\{(?P<body>.*?)\n\}",
            self.open_interface,
        )
        self.assertIsNotNone(fade_arena)
        body = fade_arena.group("body")
        self.assertRegex(body, r"(?s)Redraw\(\).*?Copy\(\s*display.*?FadeDisplayWithPalette")
        self.assertRegex(
            body,
            r"FadeDisplayWithPalette\(\s*top\s*,\s*srt\.getPosition\(\)\s*,\s*5\s*,\s*300\s*,\s*5\s*\)",
        )
        self.assertRegex(
            self.open_ui_tool,
            r"const\s+int32_t\s+stepDelay\s*=\s*fadeTimeMs\s*/\s*frameCount",
        )
        self.assertRegex(
            self.open_ui_tool,
            r"(?s)while\s*\(.*?ApplyPalette\(\s*shadow\s*,\s*paletteId\s*\).*?\+\+frameNumber",
        )

    def test_open_casualty_geometry_is_equal_column_rtl_and_number_below(self) -> None:
        dialogs = self.open_dialogs
        self.assertRegex(
            dialogs,
            r"Army::drawSingleDetailedMonsterLine\(\s*killedInAttackingArmy\s*,\s*"
            r"summaryRoi\.x\s*\+\s*13\s*,\s*casualtiesOffsetY\s*\+\s*36\s*,\s*"
            r"roi\.width\s*-\s*47\s*\)",
        )
        self.assertRegex(
            dialogs,
            r"Army::drawSingleDetailedMonsterLine\(\s*killedInDefendingArmy\s*,\s*"
            r"summaryRoi\.x\s*\+\s*13\s*,\s*casualtiesOffsetY\s*\+\s*96\s*,\s*"
            r"roi\.width\s*-\s*47\s*\)",
        )

        helper = self.open_army_ui
        self.assertRegex(helper, r"count\s*=\s*troops\.GetOccupiedSlotCount\(\)")
        self.assertIn("isRightToLeftRender = true", helper)
        self.assertRegex(helper, r"const\s+double\s+chunk\s*=\s*width\s*/\s*static_cast<double>\(\s*count\s*\)")
        self.assertRegex(helper, r"cx\s*\+=\s*static_cast<int32_t>\(\s*chunk\s*/\s*2\s*\)")
        self.assertRegex(helper, r"slots\s*-\s*slot\s*-\s*1")
        self.assertRegex(
            helper,
            r"posX\s*=\s*isRightToLeftRender\s*\?\s*"
            r"\(\s*cx\s*\+\s*static_cast<int32_t>\(\s*chunk\s*\*\s*\(\s*count\s*-\s*1\s*\)\s*\)\s*\)",
        )
        self.assertRegex(helper, r"posX\s*-\s*monster\.width\(\)\s*/\s*2\s*\+\s*monster\.x\(\)\s*\+\s*2")
        self.assertRegex(helper, r"text\.draw\(\s*posX\s*-\s*text\.width\(\)\s*/\s*2\s*,\s*cy\s*\+\s*29")

    def test_production_fresh_result_capture_fsm(self) -> None:
        init = canonical_asm(source_block(self.asm, "Battle_ResultAnimInit"))
        self.assertNotIn(
            "BATTLEEXITLATCH",
            "".join(init),
            "result entry must not inherit the live-battle click latch",
        )
        ordered_positions(init, ("XOR A", "LD (BattleResultInput), A"))

        update = source_block(self.asm, "Battle_Update", "Battle_MoveActive")
        result = local_block(update, ".result_wait", ".pressed")
        lines = canonical_asm(result)
        self.assertNotIn(
            "BATTLEEXITLATCH",
            "".join(lines),
            "result modal input needs its own capture state",
        )
        for label in (".RWAIT_RELEASE:", ".RARMED:", ".RCAPTURED:", ".RHOLD:"):
            self.assertIn(label, lines)

        # State 0 drains the killing click.  State 3 drains a press which began
        # outside OK, so dragging into the button can never synthesize a click.
        wait_release = canonical_asm(local_block(result, ".rwait_release", ".rarmed"))
        ordered_positions(
            wait_release,
            ("CALL Input_MouseLMB", "JR NZ, .rhold", "LD A, 1", "LD (BattleResultInput), A"),
        )
        ignored_hold = canonical_asm(local_block(result, ".result_wait", ".rwait_release"))
        ordered_positions(
            ignored_hold,
            ("CP 2", "JR Z, .rcaptured", "CALL Input_MouseLMB", "LD A, 1", "LD (BattleResultInput), A"),
        )

        # State 1 records whether the press began inside.  State 2 retains that
        # capture through drag-out and activates only on release-inside.
        armed = canonical_asm(local_block(result, ".rarmed", ".rcaptured"))
        ordered_positions(
            armed,
            (
                "CALL Input_MouseLMB",
                "JR Z, .rhold",
                "CALL Battle_ResultOkHit",
                "LD A, 3",
                "JR Z, .rsetstate",
                "DEC A",
                "LD (BattleResultInput), A",
            ),
        )
        captured = canonical_asm(local_block(result, ".rcaptured", ".rhold"))
        ordered_positions(
            captured,
            (
                "CALL Input_MouseLMB",
                "JR NZ, .rhold",
                "LD A, 1",
                "LD (BattleResultInput), A",
                "CALL Battle_ResultOkHit",
                "JP NZ, .exit",
            ),
        )

        render = source_block(self.asm, "Render_Battle")
        pressed = canonical_asm(local_block(render, ".winsdone", ".no_result"))
        ordered_positions(
            pressed,
            (
                "LD A, (BattleResultInput)",
                "CP 2",
                "CALL Battle_ResultOkHit",
                "JR Z, .no_result_pressed",
                "LD HL, Battle_WinOkayPressed_DL",
            ),
        )

    def test_production_result_enter_and_escape_close(self) -> None:
        update = source_block(self.asm, "Battle_Update", "Battle_MoveActive")
        armed = canonical_asm(local_block(update, ".rarmed", ".rcaptured"))
        ordered_positions(
            armed,
            (
                "CALL Input_Esc",
                "JP NZ, .exit",
                "LD A, (Input_KEnter)",
                "OR A",
                "JP NZ, .exit",
                "CALL Input_MouseLMB",
            ),
        )

    def test_production_renders_final_corpses_and_survivors_below_dialog(self) -> None:
        render = canonical_asm(source_block(self.asm, "Render_Battle"))
        positions = ordered_positions(
            render,
            (
                "LD A, (BattleResult)",
                "OR A",
                "JP NZ, .result_units",
                ".result_units:",
                "LD A, 1",
                "LD (BattleCorpsePass), A",
                "CALL Battle_DrawUnitsPass",
                "XOR A",
                "LD (BattleCorpsePass), A",
                "CALL Battle_DrawUnitsPass",
                ".winsdone:",
                "LD A, (BattleResult)",
                "LD HL, Battle_WinDlg_DL",
            ),
        )
        self.assertLess(
            positions[6],
            positions[-1],
            "corpse pass must be emitted before the modal result window",
        )
        self.assertLess(
            positions[9],
            positions[-1],
            "survivor pass must be emitted before the modal result window",
        )

    def test_production_casualty_rows_use_exact_open_baselines(self) -> None:
        actual = (
            assignment_expression(self.pack, "compose_win_dialog", "cas_atk_ly"),
            assignment_expression(self.pack, "compose_win_dialog", "cas_def_ly"),
        )
        self.assertEqual(
            actual,
            ("cofs+36", "cofs+96"),
            "Open passes casualtiesOffsetY+36/+96 to drawSingleDetailedMonsterLine",
        )

    def test_production_casualties_use_equal_columns_in_rtl_order(self) -> None:
        draw_main = canonical_asm(
            source_block(self.asm, "Battle_DrawCasualtyBlock", "Battle_CasTypeW")
        )
        self.assertNotIn(
            "CALLBATTLE_CASTYPEW",
            draw_main,
            "a tight icon+number block is not Open's width/count equal-column layout",
        )
        self.assertFalse(
            any("CAS_TYPEGAP" in line for line in draw_main),
            "fixed gaps between occupied types must not replace width/occupiedCount columns",
        )

        geometry_pattern = r"CAS(?:UALTY|UALTIES)?.*(?:COLUMN|CHUNK|CENTER)|CAS(?:COLUMN|CHUNK|CENTER)"
        candidates: list[tuple[str, str, list[int]]] = []
        equates = parse_equates(self.asm, self.generated, self.generated_speed)
        for source in (self.asm, self.generated, self.generated_speed):
            for label in global_labels(source, geometry_pattern):
                candidates.append((source, label, numeric_data_values(source, label, equates)))

        self.assertTrue(
            candidates,
            "production needs auditable casualty column/chunk metadata for occupied counts 1..4",
        )

        # Exact Open centers, relative to the 288px line start, in the order in
        # which slots are rendered (right to left): N=1, then N=2, N=3, N=4.
        centers = (144, 216, 72, 240, 144, 48, 252, 180, 108, 36)
        chunks = (288, 144, 96, 72)
        center_forms = (
            centers,
            scaled_vertex(centers, rounded=False),
            scaled_vertex(centers, rounded=True),
        )
        chunk_forms = (
            chunks,
            scaled_vertex(chunks, rounded=False),
            scaled_vertex(chunks, rounded=True),
        )

        pipeline = source_block(self.asm, "Battle_DrawCasualtyBlock", "Battle_RenderArrow")
        pipeline_upper = pipeline.upper()
        exact_center_table = any(
            any(contains_subsequence(values, form) for form in center_forms)
            and label.upper() in pipeline_upper
            for _source, label, values in candidates
        )
        chunk_table = any(
            any(contains_subsequence(values, form) for form in chunk_forms)
            and label.upper() in pipeline_upper
            for _source, label, values in candidates
        )
        rtl_evidence = bool(
            re.search(r"right\s*[- ]?to\s*[- ]?left|\brtl\b|справа\s+налево", pipeline, re.IGNORECASE)
        ) and bool(re.search(r"(?mi)^\s*DEC\s+[ABC]\b", pipeline))

        self.assertTrue(
            exact_center_table or (chunk_table and rtl_evidence),
            "expected exact center LUT [144;216,72;240,144,48;252,180,108,36], "
            "or chunk LUT [288,144,96,72] consumed by an explicit RTL loop",
        )
        self.assertRegex(
            pipeline,
            r"(?i)BattleCas(?:ualty)?(?:Occupied|SlotCount|TypeCount|N)\b",
            "column width must be selected by the number of occupied killed-troop types",
        )

    def test_production_casualty_number_is_below_and_uses_real_glyph_widths(self) -> None:
        equates = parse_equates(self.asm, self.generated)
        number_dy = [
            (name, resolve_equate(expression, equates))
            for name, expression in equates.items()
            if re.search(r"CAS.*(?:NUM|NUMBER).*DY$", name)
        ]
        self.assertTrue(number_dy, "a named casualty number-Y offset is required")
        self.assertTrue(
            any(value in (742, 743) for _name, value in number_dy),
            f"smallWhite count must start at cy+29 logical px (742/743 FT vertex units), got {number_dy}",
        )

        pipeline = source_block(self.asm, "Battle_DrawCasualtyBlock", "Battle_RenderArrow")
        self.assertNotRegex(
            re.sub(r"\s+", "", pipeline).upper(),
            r"LDA,\(BATTLECOUNTDIGITTAB\+3\)",
            "SMALFONT digits have variable widths; summing N copies of '0' mis-centers counts",
        )

    def test_production_casualty_icons_and_numbers_are_scaled_1p6(self) -> None:
        pipeline = source_block(self.asm, "Battle_DrawCasualtyBlock", "Battle_RenderArrow")
        pipeline_upper = pipeline.upper()
        scaled_dl: list[str] = []
        for source in (self.asm, self.generated, self.generated_speed):
            for label in global_labels(source, r"CAS(?:UALTY|UALTIES)?.*(?:BEGIN|PRE).*DL"):
                block = "".join(canonical_asm(source_block(source, label)))
                if (
                    "FT_BITMAP_TRANSFORM_A160" in block
                    and "FT_BITMAP_TRANSFORM_E160" in block
                    and label.upper() in pipeline_upper
                ):
                    scaled_dl.append(label)

        if scaled_dl:
            return

        # A valid alternative is to pre-scale both icon and small-font count
        # bitmaps by exactly 1.6 and render them at transform 256.  Require
        # explicit packer evidence for both, not a comment or a scaled "None".
        icon_section = re.search(
            r"(?s)casualty_icons\s*=.*?(?=#\s*Стрела|arrow_sprites\s*=)", self.pack
        )
        digit_section = re.search(
            r"(?s)(?:count_digits|casualty_digits)\s*=.*?(?=#\s*Палитра|shadow_pal\s*=)",
            self.pack,
        )
        icon_scaled = bool(
            icon_section
            and re.search(r"(?:resize|render_text_mask).*?(?:1\.6|TEXT_SCALE)", icon_section.group(0), re.S)
        )
        digit_scaled = bool(
            digit_section
            and re.search(r"(?:resize|render_text_mask).*?(?:1\.6|TEXT_SCALE)", digit_section.group(0), re.S)
        )
        self.assertTrue(
            icon_scaled and digit_scaled,
            "casualty MONS32 icons and smallWhite numbers must either share a used FT812 "
            "transform 160 DL (1.6x) or both be pre-scaled 1.6x before transform 256",
        )

    def test_production_result_rmb_opens_exact_okay_help(self) -> None:
        update = source_block(self.asm, "Battle_Update", "Battle_MoveActive")
        result_code = local_block(update, ".result_wait", ".pressed")
        for label in global_labels(self.asm, r"RESULT.*HELP|HELP.*RESULT"):
            result_code += "\n" + source_block(self.asm, label)
        result_lines = canonical_asm(result_code)
        joined = "\n".join(result_lines)

        missing: list[str] = []
        if "CALLINPUT_MOUSERMB" not in joined:
            missing.append("result modal never polls RMB")
        if "CALLBATTLE_RESULTOKHIT" not in joined:
            missing.append("RMB path never hit-tests the result OK rectangle")
        if not re.search(r"CALL[A-Z0-9_]*HELP", joined):
            missing.append("RMB path never opens a help dialog")
        if not re.search(r"['\"]Okay['\"]\s*,\s*['\"]Click to leave the battle results\.['\"]", self.pack):
            missing.append('packer lacks exact "Okay" / "Click to leave the battle results." content')
        self.assertFalse(missing, "; ".join(missing))

    def test_production_result_fade_if_symbols_exist(self) -> None:
        fade_pattern = (
            r"(?:RESULT.*FADE|FADE.*RESULT|BATTLE_?FADE_?ARENA|BATTLE_?ARENA_?FADE)"
        )
        labels = global_labels(self.asm, fade_pattern) + global_labels(self.generated, fade_pattern)
        equates = parse_equates(self.asm, self.generated)
        fade_equates = {
            name: expression for name, expression in equates.items() if re.search(fade_pattern, name)
        }
        if not labels and not fade_equates:
            self.skipTest(
                "production result fade has no symbols yet; Open contract is palette 5, 5 steps, 300 ms"
            )

        values: dict[str, int] = {}
        for name, expression in fade_equates.items():
            try:
                values[name] = resolve_equate(expression, equates)
            except ValueError:
                continue

        steps_ok = any(
            value == 5 and re.search(r"STEP|FRAME|COUNT", name)
            for name, value in values.items()
        )
        duration_ok = any(
            value == 300 and re.search(r"TIME|DURATION|TOTAL|_MS", name)
            for name, value in values.items()
        ) or any(
            value == 60 and re.search(r"STEP.*(?:TIME|MS)|DELAY", name)
            for name, value in values.items()
        )
        palette_ok = any(
            value == 5 and "PAL" in name
            for name, value in values.items()
        )
        self.assertTrue(steps_ok, f"result fade symbols must declare exactly 5 steps, got {values}")
        self.assertTrue(duration_ok, f"result fade must declare 300 ms total (or 60 ms/step), got {values}")
        self.assertTrue(palette_ok, f"result fade must declare legacy palette transform 5, got {values}")

        entry = source_block(self.asm, "Battle_CheckEnd") + source_block(
            self.asm, "Battle_ResultAnimInit"
        )
        called = any(re.search(rf"(?mi)\bCALL\s+{re.escape(label)}\b", entry) for label in labels)
        self.assertTrue(called, "declared result fade is not called before/while entering DialogBattleSummary")

    def test_open_result_music_reference_is_audited(self) -> None:
        self.assertGreaterEqual(
            len(re.findall(r"PlayMusic\(\s*MUS::BATTLEWIN\s*,\s*Music::PlaybackMode::PLAY_ONCE", self.open_dialogs)),
            2,
        )
        self.assertGreaterEqual(
            len(re.findall(r"PlayMusic\(\s*MUS::BATTLELOSE\s*,\s*Music::PlaybackMode::PLAY_ONCE", self.open_dialogs)),
            2,
        )

    @unittest.skip(
        "RESOURCE-BLOCKED: require real Battle Won/Battle Lost assets; do not substitute MIDI0043 scenario victory"
    )
    def test_production_result_music_uses_original_cues(self) -> None:
        # Deliberately no production assertion until the actual external/CD
        # result tracks are supplied.  Keeping this test visible prevents a
        # convenient but incorrect in-repo MIDI substitution from becoming the
        # regression contract.
        self.fail("remove the resource-blocked skip only after original result cues are available")


if __name__ == "__main__":
    unittest.main(verbosity=2)
