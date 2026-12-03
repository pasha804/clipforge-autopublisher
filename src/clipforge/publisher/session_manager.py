"""Persistent Playwright browser session manager for YouTube, TikTok, and Instagram."""

from pathlib import Path
from playwright.sync_api import sync_playwright


PLATFORMS = {
    "tiktok": {
        "url": "https://www.tiktok.com/login",
        "verify_url": "https://www.tiktok.com/creator-center/upload",
        "name": "TikTok",
    },
    "instagram": {
        "url": "https://www.instagram.com/accounts/login/",
        "verify_url": "https://www.instagram.com/",
        "name": "Instagram",
    },
    "youtube": {
        "url": "https://studio.youtube.com",
        "verify_url": "https://studio.youtube.com",
        "name": "YouTube Studio",
    },
}


def get_session_dir(sessions_root: Path | str, platform_key: str) -> Path:
    """Resolve and ensure the local session directory for a platform."""
    if platform_key not in PLATFORMS:
        raise ValueError(f"Unsupported platform '{platform_key}'. Choose from {list(PLATFORMS)}")
    path = Path(sessions_root) / platform_key
    path.mkdir(parents=True, exist_ok=True)
    return path


def connect_account(sessions_root: Path | str, platform_key: str) -> Path:
    """Launch an interactive persistent Chromium context for one-time manual login."""
    info = PLATFORMS[platform_key]
    session_dir = get_session_dir(sessions_root, platform_key)

    print(f"\nOpening persistent browser for {info['name']}...")
    print("Log in manually (Google / QR / credentials), then return here and press ENTER.")

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(session_dir),
            headless=False,
            viewport={"width": 1280, "height": 850},
            args=["--start-maximized", "--disable-blink-features=AutomationControlled"],
        )
        page = context.new_page()
        page.goto(info["url"], wait_until="domcontentloaded", timeout=60000)
        input(">>> Press ENTER after completing login in browser: ")

        state_file = Path(sessions_root) / f"{platform_key}_state.json"
        context.storage_state(path=str(state_file))
        context.close()
        return session_dir
