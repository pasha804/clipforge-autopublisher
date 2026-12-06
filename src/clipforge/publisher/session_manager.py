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


def is_platform_connected(sessions_root: Path | str, platform_key: str) -> bool:
    """Check whether a saved persistent Chromium profile or state exists for platform."""
    root = Path(sessions_root)
    state_file = root / f"{platform_key}_state.json"
    profile_dir = root / platform_key / "Default"
    return state_file.exists() or profile_dir.exists()


def launch_persistent_browser(
    playwright_instance,
    user_data_dir: Path | str,
    headless: bool = False,
    browser_channel: str = "auto",
):
    """Launch persistent Chromium context using system Chrome/Edge when preferred, with bundled fallback."""
    kwargs = {
        "user_data_dir": str(user_data_dir),
        "headless": headless,
        "viewport": {"width": 1280, "height": 850},
        "args": ["--disable-blink-features=AutomationControlled"],
    }
    channels_to_try: list[str | None]
    if browser_channel in {"chrome", "msedge"}:
        channels_to_try = [browser_channel, None]
    elif browser_channel == "auto":
        channels_to_try = ["chrome", "msedge", None]
    else:
        channels_to_try = [None]

    last_err: Exception | None = None
    for ch in channels_to_try:
        try:
            call_kwargs = dict(kwargs)
            if ch:
                call_kwargs["channel"] = ch
            return playwright_instance.chromium.launch_persistent_context(**call_kwargs)
        except Exception as exc:
            last_err = exc
            continue
    raise RuntimeError(f"Unable to launch browser context: {last_err}")


def connect_account(sessions_root: Path | str, platform_key: str, browser_channel: str = "auto", wait_seconds: int = 0) -> Path:
    """Launch an interactive persistent browser context for one-time manual login."""
    info = PLATFORMS[platform_key]
    session_dir = get_session_dir(sessions_root, platform_key)

    with sync_playwright() as p:
        context = launch_persistent_browser(p, session_dir, headless=False, browser_channel=browser_channel)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(info["url"], wait_until="domcontentloaded", timeout=60000)

        if wait_seconds > 0:
            # Used by GUI mode: poll until user closes the browser window
            try:
                page.wait_for_event("close", timeout=wait_seconds * 1000)
            except Exception:
                pass
        else:
            print(f"\nOpening persistent browser for {info['name']}...")
            print("Log in manually, then return here and press ENTER.")
            input(">>> Press ENTER after completing login in browser: ")

        state_file = Path(sessions_root) / f"{platform_key}_state.json"
        try:
            context.storage_state(path=str(state_file))
        except Exception:
            pass
        try:
            context.close()
        except Exception:
            pass
        return session_dir
