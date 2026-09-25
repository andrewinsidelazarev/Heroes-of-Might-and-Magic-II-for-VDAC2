"""Сборка закреплённого FAT32 Driver; исходники поставщика остаются неизменными."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / 'Source/ThirdParty/FAT32'


def main():
    provenance = json.loads((VENDOR / 'upstream.json').read_text(encoding='utf-8'))
    stage = ROOT / 'Build/FAT32'
    stage.mkdir(parents=True, exist_ok=True)
    for rel, expected in provenance['sources'].items():
        source = VENDOR / rel
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise SystemExit(f'Изменён закреплённый исходник FAT32: {rel}')
        target = stage / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    env = os.environ.copy()
    env.setdefault('SJASMPLUS', r'C:\z80\tsconf_project\exe\sjasmplus\sjasmplus.exe')
    subprocess.run([sys.executable, 'build.py'], cwd=stage, env=env, check=True)
    for name in ('fat32.bin', 'fat32-work.bin'):
        shutil.copy2(stage / 'build' / name, ROOT / 'Build' / name)
    shutil.copy2(stage / 'build/manifest.json', ROOT / 'Build/fat32-manifest.json')
    print('FAT32 Driver:', provenance['commit'])


if __name__ == '__main__':
    main()
