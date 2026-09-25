#!/usr/bin/env python3
"""Регрессия горячего пути Victory/Defeat: ОЗУ ZX-Evo -> FT812 без чтения SD."""
from __future__ import annotations

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT


BATTLE_PAGE = 0xA8
CACHE_CODE_PAGE = 0x90
CACHE_FIRST_PAGE = 0x20
PAGE_SIZE = 0x4000
SECTOR_SIZE = 512


def write_cache(emu: HMM2FullZ80Emulator, payload: bytes) -> None:
    """Записать линейную последовательность в физические страницы #20 и далее."""
    pos = 0
    while pos < len(payload):
        page = CACHE_FIRST_PAGE + pos // PAGE_SIZE
        offset = pos % PAGE_SIZE
        take = min(len(payload) - pos, PAGE_SIZE - offset)
        emu.mem.write_physical(page, offset, payload[pos : pos + take])
        pos += take


def write_overlay_byte(emu: HMM2FullZ80Emulator, symbol: str, value: int) -> None:
    """Изменить состояние оверлея #90, не меняя текущую страницу slot3."""
    emu.mem.write_physical(
        CACHE_CODE_PAGE,
        emu.sym[symbol] & (PAGE_SIZE - 1),
        bytes((value & 0xFF,)),
    )


def main() -> int:
    stream_pages: set[int] = set()
    for line in (ROOT / "Source" / "ASM" / "generated_map_stream.inc").read_text(
        encoding="utf-8"
    ).splitlines():
        marker = "DEFB #"
        if marker in line:
            stream_pages.add(int(line.split(marker, 1)[1].split(",", 1)[0], 16))
    missing_restore_pages = set(range(0x20, 0x54)) - stream_pages
    if missing_restore_pages:
        pages = ", ".join(f"#{page:02X}" for page in sorted(missing_restore_pages))
        raise AssertionError(
            f"Adventure_LoadMap не восстанавливает страницы кэша: {pages}"
        )

    emu = HMM2FullZ80Emulator(ROOT)
    try:
        # Diagnostics/sd.img является старой общей фикстурой. Для проверки
        # реального PAK предпочитаем актуальный образ, который синхронизирует
        # run_unreal_current.cmd; при его отсутствии остаётся штатная фикстура.
        runtime_image = ROOT.parent / "unreal_x64" / "wc.img"
        if runtime_image.is_file():
            emu.load_sd_image(runtime_image)

        emu.call(emu.sym["Platform_Init"], max_steps=12_000_000)
        emu.call(emu.sym["Input.Mouse.Initialize"], max_steps=300_000)
        emu.call(emu.sym["Input_Init"], max_steps=300_000)
        emu.cpu_write(0x0413, BATTLE_PAGE)
        emu.set_byte(emu.sym["BattleResultAnimPhase"], 0)

        pak = (ROOT / "Build" / "HMM2BATL.PAK").read_bytes()
        loss2_base = (
            emu.sym["BATTLE_RESULT_LOSS_BASE"]
            + emu.sym["BattleResultAnimLose1FrameCount"]
        )
        sequences = (
            (
                0,
                emu.sym["BATTLE_RESULT_VICTORY_BASE"],
                emu.sym["BattleResultAnimWinFirstSec"],
                emu.sym["BattleResultAnimWinFrameCount"],
            ),
            (
                1,
                emu.sym["BATTLE_RESULT_LOSS_BASE"],
                emu.sym["BattleResultAnimLose1FirstSec"],
                emu.sym["BattleResultAnimLose1FrameCount"],
            ),
            (
                2,
                loss2_base,
                emu.sym["BattleResultAnimLose2FirstSec"],
                emu.sym["BattleResultAnimLose2FrameCount"],
            ),
            (
                3,
                emu.sym["BATTLE_RESULT_LOSS_LOOP_BASE"],
                emu.sym["BattleResultAnimLose3FirstSec"],
                emu.sym["BattleResultAnimLose3FrameCount"],
            ),
        )
        frame_sectors = emu.sym["BATTLE_RESULT_ANIM_SECTORS"]
        frame_bytes = frame_sectors * SECTOR_SIZE

        sd_cmd17 = 0
        original_sd_exec = emu.sd._exec

        def count_sd_commands(command: list[int]) -> None:
            nonlocal sd_cmd17
            if (command[0] & 0x3F) == 17:
                sd_cmd17 += 1
            original_sd_exec(command)

        emu.sd._exec = count_sd_commands
        checked = 0
        total_steps = 0

        # Полный производственный путь первого кадра: bit7 заставляет один раз
        # прочитать WIN-последовательность с SD и только затем показать кадр.
        emu.set_byte(emu.sym["BattleResultAnimBuf"], 0)
        emu.set_byte(emu.sym["BattleResultAnimPhase"], 0x80)
        reads_before = sd_cmd17
        total_steps += emu.call(
            emu.sym["Battle_ResultStreamFrame"],
            a=emu.sym["BATTLE_RESULT_VICTORY_BASE"],
            max_steps=100_000_000,
        )
        preload_reads = sd_cmd17 - reads_before
        win_sectors = (
            emu.sym["BattleResultAnimWinFrameCount"]
            * emu.sym["BATTLE_RESULT_ANIM_SECTORS"]
        )
        if preload_reads < win_sectors:
            raise AssertionError(
                f"предзагрузка WIN прочитала только {preload_reads} CMD17, "
                f"нужно минимум {win_sectors}"
            )
        win_first = emu.sym["BattleResultAnimWinFirstSec"] * SECTOR_SIZE
        expected_first = pak[win_first : win_first + frame_bytes]
        ramg0 = emu.sym["BATTLE_RESULT_ANIM_RAMG0"]
        actual_first = bytes(emu.ft.ram_g[ramg0 : ramg0 + frame_bytes])
        if actual_first != expected_first:
            first_diff = next(
                i
                for i, (actual_byte, expected_byte) in enumerate(
                    zip(actual_first, expected_first)
                )
                if actual_byte != expected_byte
            )
            raise AssertionError(
                "первый WIN-кадр после SD-предзагрузки не совпал с PAK: "
                f"offset=#{first_diff:04X} actual=#{actual_first[first_diff]:02X} "
                f"expected=#{expected_first[first_diff]:02X}; "
                f"sim_errors={emu.errors}"
            )

        # Следующий кадр той же последовательности обязан пройти без единого
        # CMD17: это и есть исправляемый горячий путь реального компьютера.
        emu.set_byte(emu.sym["BattleResultAnimPhase"], 0)
        reads_before = sd_cmd17
        total_steps += emu.call(
            emu.sym["Battle_ResultStreamFrame"],
            a=emu.sym["BATTLE_RESULT_VICTORY_BASE"] + 1,
            max_steps=5_000_000,
        )
        if sd_cmd17 != reads_before:
            raise AssertionError("второй WIN-кадр повторно обратился к SD")
        hot_path_read_base = sd_cmd17

        for seq_id, flat_base, first_sector, frame_count in sequences:
            seq_start = first_sector * SECTOR_SIZE
            seq_size = frame_count * frame_bytes
            sequence_payload = pak[seq_start : seq_start + seq_size]
            if len(sequence_payload) != seq_size:
                raise AssertionError(
                    f"последовательность {seq_id}: PAK короче ожидаемого размера"
                )
            write_cache(emu, sequence_payload)
            write_overlay_byte(emu, "BRC_CachedSeq", seq_id)

            # local=1 специально пересекает три страницы:
            # 55 mod 32 = 23, значит куски имеют 9+32+14 секторов.
            local_frames = sorted({0, min(1, frame_count - 1), frame_count - 1})
            for local_frame in local_frames:
                flat_frame = flat_base + local_frame
                ping = local_frame & 1
                emu.set_byte(emu.sym["BattleResultAnimBuf"], ping)
                if checked == 0:
                    emu.set_word(emu.sym["Input.Mouse.PositionX"], 320)
                    emu.input.kempston = 0x01
                else:
                    emu.input.kempston = 0

                reads_before = sd_cmd17
                total_steps += emu.call(
                    emu.sym["Battle_ResultStreamFrame"],
                    a=flat_frame,
                    max_steps=5_000_000,
                )
                if sd_cmd17 != reads_before:
                    raise AssertionError(
                        f"seq={seq_id} frame={local_frame}: горячий кадр обратился к SD"
                    )

                expected = sequence_payload[
                    local_frame * frame_bytes : (local_frame + 1) * frame_bytes
                ]
                ramg_symbol = (
                    "BATTLE_RESULT_ANIM_RAMG1"
                    if ping
                    else "BATTLE_RESULT_ANIM_RAMG0"
                )
                ramg = emu.sym[ramg_symbol]
                actual = bytes(emu.ft.ram_g[ramg : ramg + frame_bytes])
                if actual != expected:
                    raise AssertionError(
                        f"seq={seq_id} frame={local_frame}: RAM_G не совпал с PAK"
                    )
                if emu.mem.pages[2] != 0x06 or emu.mem.pages[3] != BATTLE_PAGE:
                    raise AssertionError(
                        "после копирования не восстановлены slot2=#06/slot3=#A8"
                    )
                checked += 1

        if emu.get_word(emu.sym["Input.Mouse.PositionX"]) != 325:
            raise AssertionError("Kempston не был опрошен после RAM-копии кадра")
        hot_path_reads = sd_cmd17 - hot_path_read_base
        if hot_path_reads != 0:
            raise AssertionError(
                f"горячий путь выполнил {hot_path_reads} чтений CMD17"
            )

        print(
            f"OK: WIN предзагружен за {preload_reads} CMD17; следующий и ещё "
            f"{checked} кадров из 4 последовательностей: SD CMD17=0; "
            f"Kempston 320->325; {total_steps} инструкций"
        )
        return 0
    finally:
        close = getattr(emu, "close", None)
        if close is not None:
            close()


if __name__ == "__main__":
    raise SystemExit(main())
