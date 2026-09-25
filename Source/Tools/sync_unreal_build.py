#!/usr/bin/env python3
"""Synchronize and verify the complete HMM2 runtime used by local Unreal.

The battle overlay is streamed from wc.img/HMM2SCN.PAK on Battle_Enter, so
copying only the standalone SPG is not a valid deployment.  This tool updates
both sources, reads every deployed file back, and refuses to write while any
Unreal.exe process is running.  It never launches a hidden process.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from inject_hmm2_to_wc_img import Fat32Image, read_package_file  # noqa: E402


IMAGE_FILES = {
    "HMM2_VD2.SPG": "hmm2_vdac2.spg",
    "HMM2MENU.PAK": "HMM2MENU.PAK",
    "HMM2UI.PAK": "HMM2UI.PAK",  # optional in the current wave
    "HMM2MAP.PAK": "HMM2MAP.PAK",
    "HMM2TOWN.PAK": "HMM2TOWN.PAK",
    "HMM2BATL.PAK": "HMM2BATL.PAK",
    "HMM2HISC.PAK": "HMM2HISC.PAK",
    "HMM2SCN.PAK": "HMM2SCN.PAK",
}


class ProcessEntry32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def unreal_pids() -> list[int]:
    """Enumerate Unreal.exe without spawning tasklist/PowerShell helpers."""

    if os.name != "nt":
        return []
    snapshot = ctypes.windll.kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
    invalid_handle = ctypes.c_void_p(-1).value
    if snapshot == invalid_handle:
        raise ctypes.WinError()
    entry = ProcessEntry32W()
    entry.dwSize = ctypes.sizeof(entry)
    pids: list[int] = []
    try:
        ok = ctypes.windll.kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.casefold() == "unreal.exe":
                pids.append(int(entry.th32ProcessID))
            ok = ctypes.windll.kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        ctypes.windll.kernel32.CloseHandle(snapshot)
    return sorted(pids)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def atomic_copy(src: Path, dst: Path) -> None:
    temp = dst.with_name(dst.name + ".hmm2-sync.tmp")
    try:
        shutil.copy2(src, temp)
        if temp.read_bytes() != src.read_bytes():
            raise RuntimeError(f"temporary copy mismatch: {temp}")
        os.replace(temp, dst)
    finally:
        if temp.exists():
            temp.unlink()


def expected_files() -> dict[str, Path]:
    result: dict[str, Path] = {}
    for image_name, build_name in IMAGE_FILES.items():
        source = ROOT / "Build" / build_name
        if source.exists():
            result[image_name] = source
    required = {
        "HMM2_VD2.SPG",
        "HMM2MENU.PAK",
        "HMM2MAP.PAK",
        "HMM2TOWN.PAK",
        "HMM2BATL.PAK",
        "HMM2HISC.PAK",
        "HMM2SCN.PAK",
    }
    missing = sorted(required - result.keys())
    if missing:
        raise RuntimeError("missing fresh Build artifacts: " + ", ".join(missing))
    return result


def verify_runtime(unreal_dir: Path) -> dict[str, dict[str, object]]:
    sources = expected_files()
    standalone = unreal_dir / "hmm2_vdac2.spg"
    wc_img = unreal_dir / "wc.img"
    if not standalone.is_file():
        raise RuntimeError(f"missing standalone SPG: {standalone}")
    if not wc_img.is_file():
        raise RuntimeError(f"missing disk image: {wc_img}")

    report: dict[str, dict[str, object]] = {}
    source_spg = sources["HMM2_VD2.SPG"].read_bytes()
    deployed_spg = standalone.read_bytes()
    if deployed_spg != source_spg:
        raise RuntimeError("standalone unreal_x64/hmm2_vdac2.spg is stale")
    report["hmm2_vdac2.spg"] = {
        "bytes": len(deployed_spg),
        "sha256": sha256(deployed_spg),
    }

    image = Fat32Image(wc_img)
    for image_name, source in sources.items():
        expected = source.read_bytes()
        actual = read_package_file(image, image_name)
        if actual != expected:
            raise RuntimeError(f"wc.img /Games/HMM2/{image_name} is stale")
        report[f"wc.img:/Games/HMM2/{image_name}"] = {
            "bytes": len(actual),
            "sha256": sha256(actual),
        }
    return report


def write_manifest(unreal_dir: Path, files: dict[str, dict[str, object]]) -> None:
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    manifest = {
        "project": str(ROOT),
        "commit": commit,
        "synced_utc": datetime.now(timezone.utc).isoformat(),
        "files": files,
    }
    target = unreal_dir / "hmm2_build_manifest.json"
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.replace(temp, target)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Synchronize Build SPG+PAKs with the local visible Unreal runtime."
    )
    parser.add_argument(
        "--unreal-dir",
        type=Path,
        default=Path.home() / "Desktop" / "unreal_x64",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check-only",
        action="store_true",
        help="read and compare everything without writing",
    )
    mode.add_argument(
        "--guard-closed",
        action="store_true",
        help="only verify that no Unreal.exe is running",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    unreal_dir = args.unreal_dir.resolve()
    if not (unreal_dir / "Unreal.exe").is_file():
        raise SystemExit(f"ERROR: Unreal.exe not found in {unreal_dir}")

    running = unreal_pids()
    if args.guard_closed:
        if running:
            raise SystemExit(
                f"REFUSING: close visible Unreal PID(s) {running} before build/deploy"
            )
        print("UNREAL CLOSED GUARD OK")
        return 0
    if running and not args.check_only:
        raise SystemExit(
            "REFUSING to modify the runtime while visible Unreal is running; "
            f"close PID(s) {running} first"
        )

    if not args.check_only:
        expected_files()  # fail before touching either deployment target
        inject = HERE / "inject_hmm2_to_wc_img.py"
        subprocess.run(
            [sys.executable, "-u", str(inject), "--base-img", str(unreal_dir / "wc.img")],
            cwd=ROOT,
            check=True,
        )
        atomic_copy(ROOT / "Build" / "hmm2_vdac2.spg", unreal_dir / "hmm2_vdac2.spg")

    report = verify_runtime(unreal_dir)
    if not args.check_only:
        write_manifest(unreal_dir, report)
    mode = "CHECK" if args.check_only else "SYNC"
    print(f"{mode} OK: {unreal_dir}")
    for name, info in report.items():
        print(f"  {name} {info['bytes']} sha256={info['sha256']}")
    if running:
        print(f"  visible Unreal PID(s) present: {running}; read-only check only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
