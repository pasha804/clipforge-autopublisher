#!/usr/bin/env python3
"""Build commercial GUI Windows ClipForgeStudio.exe package via PyInstaller (strictly on E:\\)."""

import os
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
WORK_DIR = ROOT / "build_tmp"
SPEC_DIR = ROOT / "build_tmp"
ENTRY = ROOT / "src" / "clipforge" / "desktop_entry.py"


def _prepare_private_secret() -> Path | None:
    """Inject owner-only signing secret from Seller KeyGen vault into compiled EXE (never committed to git)."""
    secret_file = Path(r"E:\location\ClipForge_Seller_KeyGen\secret.key")
    env_sec = os.environ.get("CLIPFORGE_LICENSE_SECRET", "").strip()
    secret_val = env_sec
    if not secret_val and secret_file.exists():
        secret_val = secret_file.read_text(encoding="utf-8").strip()
    if not secret_val:
        return None
    target = ROOT / "src" / "clipforge" / "studio" / "_private_secret.py"
    target.write_text(f'PRIVATE_SIGNING_SECRET = "{secret_val}"\n', encoding="utf-8")
    print(f"Injected private HMAC signing secret from Seller Vault ({secret_val[:10]}...)")
    return target


def build():
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    # Ensure latest 7 viral preview PNGs are freshly generated before packaging
    sys.path.insert(0, str(ROOT / "src"))
    from clipforge.editor.preview_gen import generate_all_previews

    generate_all_previews(ROOT / "assets" / "template_previews")
    injected_secret_file = _prepare_private_secret()

    icon_path = ROOT / "assets" / "brand" / "clipforge_icon.ico"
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
        *(["--icon", str(icon_path)] if icon_path.exists() else []),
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
        "--hidden-import",
        "patchright",
        "--hidden-import",
        "patchright.sync_api",
        "--hidden-import",
        "cv2",
        "--collect-all",
        "patchright",
        "--collect-data",
        "faster_whisper",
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
    try:
        subprocess.run(cmd, check=True)
    finally:
        if injected_secret_file and injected_secret_file.exists():
            injected_secret_file.unlink(missing_ok=True)

    app_out = DIST_DIR / "ClipForgeStudio"
    bin_dir = app_out / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for exe_name in ["ffmpeg.exe", "ffprobe.exe", "yt-dlp.exe"]:
        found = shutil.which(exe_name)
        if found:
            shutil.copy2(found, bin_dir / exe_name)
            print(f"Bundled {exe_name} -> {bin_dir / exe_name}")

    shutil.copytree(ROOT / "assets", app_out / "assets", dirs_exist_ok=True)

    # Bundle offline faster-whisper-tiny model (~75 MB) so captions work 100% offline with ZERO HuggingFace 429!
    model_dst = app_out / "models" / "faster-whisper-tiny"
    hf_snaps = Path.home() / ".cache" / "huggingface" / "hub" / "models--Systran--faster-whisper-tiny" / "snapshots"
    model_src = None
    if (ROOT / "models" / "faster-whisper-tiny" / "model.bin").exists():
        model_src = ROOT / "models" / "faster-whisper-tiny"
    elif hf_snaps.exists():
        for snap in sorted(hf_snaps.iterdir(), reverse=True):
            if snap.is_dir() and (snap / "model.bin").exists() and (snap / "config.json").exists():
                model_src = snap
                break
    if model_src is not None:
        model_dst.mkdir(parents=True, exist_ok=True)
        for fname in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
            fpath = model_src / fname
            if fpath.exists():
                shutil.copy2(fpath, model_dst / fname)
        print(f"Bundled offline Whisper-tiny model -> {model_dst}")
    else:
        print("⚠ WARNING: Offline faster-whisper-tiny model not found locally; customers will need HuggingFace access.")

    # Copy quick installer helper into dist/
    inst_bat = ROOT / "installer" / "Install_ClipForge_Desktop.bat"
    if inst_bat.exists():
        shutil.copy2(inst_bat, DIST_DIR / "Install_ClipForge_Desktop.bat")

    print(f"\n✅ Commercial GUI release built at: {app_out / 'ClipForgeStudio.exe'}")


if __name__ == "__main__":
    build()
