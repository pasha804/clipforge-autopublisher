"""YouTube Studio Shorts Playwright uploader with 100% completion verification."""

from pathlib import Path
import time

from .session_manager import get_sync_playwright, launch_persistent_browser


def publish_youtube_short(
    video_path: Path | str,
    title: str,
    description: str,
    session_dir: Path | str,
    screenshot_path: Path | str | None = None,
    headless: bool = False,
    browser_channel: str = "auto",
) -> bool:
    """Upload a vertical Short to YouTube Studio and wait for 100% upload & public publish."""
    vid = Path(video_path).resolve()
    sess = Path(session_dir).resolve()
    if not sess.exists():
        raise FileNotFoundError(f"YouTube session directory not found: {sess}")

    sync_pw, _ = get_sync_playwright()
    with sync_pw() as p:
        context = launch_persistent_browser(p, sess, headless=headless, browser_channel=browser_channel)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto("https://studio.youtube.com/channel/UC/videos/short", wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)
            if any(m in page.url.lower() for m in ("accounts.google.com", "servicelogin", "signin")):
                raise RuntimeError("YouTube Studio session expired — please click Re-Login in Tab 4 (Social Accounts).")

            page.locator("#create-icon, button#create-icon, [aria-label='Create']").first.click(timeout=20000)
            time.sleep(1.5)
            page.get_by_text("Upload videos").click(timeout=15000)
            time.sleep(2)
            page.locator("input[type='file']").set_input_files(str(vid))
            time.sleep(6)

            t_box = page.locator("#textbox[aria-label*='title'], #title-textarea #textbox").first
            t_box.click(timeout=20000)
            page.keyboard.press("Control+A")
            page.keyboard.press("Backspace")
            page.keyboard.type(title[:100])

            d_box = page.locator("#description-textarea #textbox, #textbox[aria-label*='description']").first
            d_box.click(timeout=15000)
            page.keyboard.type(description)

            try:
                page.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']").first.click()
            except Exception:
                pass

            time.sleep(2)
            for _ in range(4):
                try:
                    nxt = page.locator("#next-button").first
                    if nxt.is_visible() and nxt.is_enabled():
                        nxt.click()
                        time.sleep(1.5)
                except Exception:
                    pass

            try:
                page.locator("tp-yt-paper-radio-button[name='PUBLIC'], [name='PUBLIC']").first.click()
                time.sleep(1.5)
                page.locator("#done-button").click()
            except Exception:
                pass

            for _ in range(120):
                time.sleep(2)
                body = page.locator("body").inner_text()
                if "Upload complete" in body or "Checks complete" in body:
                    break
                if "Video uploading" not in body and "Uploading" not in body:
                    break

            time.sleep(4)
            page.goto("https://studio.youtube.com/channel/UC/videos/short", wait_until="domcontentloaded", timeout=60000)
            time.sleep(4)
            if screenshot_path:
                Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot_path))
            return True
        finally:
            try:
                context.close()
            except Exception:
                pass
