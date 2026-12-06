#!/usr/bin/env python3
"""Build standalone Windows ClipForgeStudio.exe package via PyInstaller (strictly on E:\\)."""

from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
WORK_DIR = ROOT / "build_tmp"
SPEC_DIR = ROOT / "build_tmp"
ENTRY = ROOT / "src" / "clipforge" / "desktop_entry.py"


def build():
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        "ClipForgeStudio",
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(WORK_DIR),
        "--specpath",
        str(SPEC_DIR),
        "--paths",
        str(ROOT / "src"),
        "--add-data",
        f"{ROOT / 'src' / 'clipforge' / 'ui'};clipforge/ui",
        "--add-data",
        f"{ROOT / 'assets'};assets",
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
        "--hidden-import",
        "clipforge.studio.server",
        str(ENTRY),
    ]
    print("Running PyInstaller build...")
    subprocess.run(cmd, check=True)

    # Bundle external tools (ffmpeg, ffprobe, yt-dlp) into release bin/ folder so buyers need 0 extra installs
    app_out = DIST_DIR / "ClipForgeStudio"
    bin_dir = app_out / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for exe_name in ["ffmpeg.exe", "ffprobe.exe", "yt-dlp.exe"]:
        found = shutil.which(exe_name)
        if found:
            shutil.copy2(found, bin_dir / exe_name)
            print(f"Bundled {exe_name} -> {bin_dir / exe_name}")

    # Copy assets alongside executable for get_app_base_dir() resolution
    shutil.copytree(ROOT / "assets", app_out / "assets", dirs_exist_ok=True)
    print(f"\n✅ Standalone release built at: {app_out / 'ClipForgeStudio.exe'}")


if __name__ == "__main__":
    build()
