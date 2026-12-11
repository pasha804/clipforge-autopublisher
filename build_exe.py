#!/usr/bin/env python3
"""Build commercial GUI Windows ClipForgeStudio.exe package via PyInstaller (strictly on E:\\)."""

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

    # Ensure latest 7 viral preview PNGs are freshly generated before packaging
    sys.path.insert(0, str(ROOT / "src"))
    from clipforge.editor.preview_gen import generate_all_previews

    generate_all_previews(ROOT / "assets" / "template_previews")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--noconsole",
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
        f"{ROOT / 'src' / 'clipforge' / 'config'};clipforge/config",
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
        "--hidden-import",
        "pystray._win32",
        "--hidden-import",
        "multipart",
        "--hidden-import",
        "yt_dlp",
        "--collect-submodules",
        "yt_dlp.extractor",
        "--exclude-module",
        "PySide6",
        "--exclude-module",
        "shiboken6",
        "--exclude-module",
        "matplotlib",
        "--exclude-module",
        "pandas",
        "--exclude-module",
        "scipy",
        "--exclude-module",
        "pyarrow",
        "--exclude-module",
        "pygame",
        "--exclude-module",
        "tkinter",
        str(ENTRY),
    ]
    print("Running commercial PyInstaller GUI build...")
    subprocess.run(cmd, check=True)

    app_out = DIST_DIR / "ClipForgeStudio"
    bin_dir = app_out / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for exe_name in ["ffmpeg.exe", "ffprobe.exe", "yt-dlp.exe"]:
        found = shutil.which(exe_name)
        if found:
            shutil.copy2(found, bin_dir / exe_name)
            print(f"Bundled {exe_name} -> {bin_dir / exe_name}")

    shutil.copytree(ROOT / "assets", app_out / "assets", dirs_exist_ok=True)
    # Copy quick installer helper into dist/
    inst_bat = ROOT / "installer" / "Install_ClipForge_Desktop.bat"
    if inst_bat.exists():
        shutil.copy2(inst_bat, DIST_DIR / "Install_ClipForge_Desktop.bat")

    print(f"\n✅ Commercial GUI release built at: {app_out / 'ClipForgeStudio.exe'}")


if __name__ == "__main__":
    build()
