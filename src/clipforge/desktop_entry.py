"""Standalone Desktop Launcher (.exe entrypoint) for ClipForge Studio."""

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
                subprocess.Popen([exe, f"--app={url}", "--window-size=1380,900"])
                return
            except Exception:
                pass
    webbrowser.open(url)


def main() -> int:
    # Ensure bundled bin/ (ffmpeg.exe, yt-dlp.exe) is prioritized on PATH when running as .exe
    base_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
    bin_dir = base_dir / "bin"
    if bin_dir.exists():
        os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")

    port = _find_free_port()
    url = f"http://127.0.0.1:{port}"
    app = create_app()

    def _delayed_open():
        time.sleep(1.2)
        if os.environ.get("CLIPFORGE_NO_BROWSER", "").strip() not in ("1", "true", "yes"):
            _launch_app_window(url)

    threading.Thread(target=_delayed_open, daemon=True).start()
    print(f"ClipForge Studio running at {url}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
