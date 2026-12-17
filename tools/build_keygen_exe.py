#!/usr/bin/env python3
"""Build standalone Seller-Only ClipForgeKeyGen.exe strictly on E:\\location\\ClipForge_Seller_KeyGen."""

from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
SELLER_OUT = Path(r"E:\location\ClipForge_Seller_KeyGen")
WORK_DIR = ROOT / "build_tmp_keygen"
ENTRY = ROOT / "tools" / "keygen_studio.py"


def build():
    SELLER_OUT.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    dist_dir = WORK_DIR / "dist"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--noconsole",
        "--name",
        "ClipForgeKeyGen",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(WORK_DIR / "build"),
        "--specpath",
        str(WORK_DIR),
        "--paths",
        str(ROOT / "src"),
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols",
        "--hidden-import",
        "uvicorn.protocols.http",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--exclude-module",
        "playwright",
        "--exclude-module",
        "patchright",
        "--exclude-module",
        "cv2",
        "--exclude-module",
        "PIL",
        "--exclude-module",
        "yt_dlp",
        "--exclude-module",
        "faster_whisper",
        "--exclude-module",
        "torch",
        "--exclude-module",
        "matplotlib",
        "--exclude-module",
        "pandas",
        "--exclude-module",
        "scipy",
        str(ENTRY),
    ]
    print("Building standalone Owner-Only ClipForgeKeyGen.exe...")
    subprocess.run(cmd, check=True)

    exe_src = dist_dir / "ClipForgeKeyGen.exe"
    exe_dst = SELLER_OUT / "ClipForgeKeyGen.exe"
    shutil.copy2(exe_src, exe_dst)

    bat = SELLER_OUT / "Launch_Seller_KeyGen.bat"
    bat.write_text(
        "@echo off\r\n"
        "title ClipForge Seller KeyGen Studio (Owner Only)\r\n"
        'start "" "%~dp0ClipForgeKeyGen.exe"\r\n'
        "exit /b 0\r\n",
        encoding="utf-8",
    )
    shutil.rmtree(WORK_DIR, ignore_errors=True)
    print(f"\n✅ Seller KeyGen Studio built cleanly at: {exe_dst}")


if __name__ == "__main__":
    build()
