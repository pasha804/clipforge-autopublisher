"""Standalone Desktop Launcher (.exe entrypoint) with Windows System Tray keep-alive."""

import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import webbrowser
import uvicorn

from clipforge.studio.server import create_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _launch_app_window(url: str) -> None:
    """Open Studio UI in borderless Edge/Chrome App Mode, falling back to default browser."""
    browser_candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ]
    for exe in browser_candidates:
        if Path(exe).exists():
            try:
                subprocess.Popen([exe, f"--app={url}", "--window-size=1420,920"])
                return
            except Exception:
                pass
    webbrowser.open(url)


def _create_tray_icon_image():
    from PIL import Image, ImageDraw
    from clipforge.studio.storage import get_app_base_dir

    brand_icon = get_app_base_dir() / "assets" / "brand" / "clipforge_icon.png"
    if brand_icon.exists():
        try:
            return Image.open(brand_icon).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
        except Exception:
            pass

    img = Image.new("RGBA", (64, 64), (10, 14, 22, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([4, 4, 60, 60], radius=14, fill=(15, 23, 42, 255), outline=(56, 189, 248, 255), width=4)
    d.polygon([(24, 18), (48, 32), (24, 46)], fill=(168, 85, 247, 255))
    return img


def _start_system_tray(url: str, server: uvicorn.Server) -> bool:
    """Run Windows System Tray icon so Scheduled Daily Posts keep running even when window closes."""
    try:
        import pystray
    except Exception:
        return False

    def _on_open(icon, item):
        _launch_app_window(url)

    def _on_quit(icon, item):
        server.should_exit = True
        icon.stop()

    icon = pystray.Icon(
        "ClipForgeStudio",
        _create_tray_icon_image(),
        "ClipForge Studio v2.1 (Scheduler Active)",
        menu=pystray.Menu(
            pystray.MenuItem("Open ClipForge Studio", _on_open, default=True),
            pystray.MenuItem("Quit ClipForge Studio", _on_quit),
        ),
    )
    threading.Thread(target=icon.run, daemon=True).start()
    return True


def _ensure_safe_stdio(log_dir: Path) -> None:
    """In PyInstaller --noconsole mode sys.stdout/stderr are None; bind them to a real log file."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "studio_runtime.log"
    if sys.stdout is None:
        sys.stdout = open(log_path, "a", encoding="utf-8", buffering=1)
    if sys.stderr is None:
        sys.stderr = open(log_path, "a", encoding="utf-8", buffering=1)


def main() -> int:
    parser = argparse.ArgumentParser(description="ClipForge Studio Desktop Launcher")
    parser.add_argument("--minimized", action="store_true", help="Start minimized in system tray for scheduled posts")
    parser.add_argument("--data-root", default="", help="Optional custom data directory override")
    parser.add_argument("--port", type=int, default=0, help="Optional fixed localhost port")
    args, _ = parser.parse_known_args()

    # Ensure bundled bin/ (ffmpeg.exe, ffprobe.exe, yt-dlp.exe) is prioritized on PATH
    base_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
    bin_dir = base_dir / "bin"
    if bin_dir.exists():
        os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")

    data_root = args.data_root.strip() or None
    from clipforge.studio.storage import resolve_default_data_root

    log_dir = Path(data_root) if data_root else resolve_default_data_root()
    _ensure_safe_stdio(log_dir)

    port = args.port if args.port > 0 else _find_free_port()
    url = f"http://127.0.0.1:{port}"
    app = create_app(data_root=data_root)

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", log_config=None)
    server = uvicorn.Server(config)

    no_browser = os.environ.get("CLIPFORGE_NO_BROWSER", "").strip() in ("1", "true", "yes")
    if not no_browser:
        _start_system_tray(url, server)

    def _delayed_open():
        time.sleep(1.2)
        if not no_browser and not args.minimized:
            _launch_app_window(url)

    threading.Thread(target=_delayed_open, daemon=True).start()
    print(f"ClipForge Studio running at {url}", flush=True)
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
