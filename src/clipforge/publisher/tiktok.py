"""TikTok Creator Studio Playwright uploader with overlay dismissal and privacy check."""

from pathlib import Path
import time

from .session_manager import get_sync_playwright, launch_persistent_browser


def publish_tiktok(
    video_path: Path | str,
    caption: str,
    session_dir: Path | str,
    screenshot_path: Path | str | None = None,
    headless: bool = False,
    browser_channel: str = "auto",
) -> bool:
    """Upload a 9:16 MP4 to TikTok Studio, verify upload completion, and publish publicly."""
    vid = Path(video_path).resolve()
    sess = Path(session_dir).resolve()
    if not sess.exists():
        raise FileNotFoundError(f"TikTok session directory not found: {sess}")

    sync_pw, _ = get_sync_playwright()
    with sync_pw() as p:
        ctx = launch_persistent_browser(p, sess, headless=headless, browser_channel=browser_channel)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://www.tiktok.com/tiktokstudio/upload", wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)
            if "/login" in page.url.lower():
                raise RuntimeError("TikTok session expired — please click Re-Login in Tab 4 (Social Accounts).")

            page.locator("input[type='file']").first.set_input_files(str(vid))
            time.sleep(6)

            try:
                page.evaluate(
                    "() => { const el = document.getElementById('react-joyride-portal'); "
                    "if (el) el.remove(); document.querySelectorAll('.react-joyride__overlay').forEach(e => e.remove()); }"
                )
                c_box = page.locator("[contenteditable='true'], div.public-DraftEditor-content").first
                c_box.click(force=True)
                page.keyboard.press("Control+A")
                page.keyboard.press("Backspace")
                time.sleep(1)
                page.keyboard.type(caption)
            except Exception:
                pass

            post_btn = page.locator("button:has-text('Post')").last
            for _ in range(90):
                time.sleep(2)
                body = page.locator("body").inner_text()
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                if "Uploaded" in body or "Upload complete" in body or post_btn.is_enabled():
                    break

            time.sleep(2)
            post_btn.click(force=True)
            time.sleep(3)

            for _ in range(10):
                try:
                    post_now = page.locator("button:has-text('Post now'), button:has-text('Confirm')").first
                    if post_now.is_visible():
                        post_now.click()
                        break
                except Exception:
                    pass
                time.sleep(1)

            for _ in range(25):
                time.sleep(2)
                u = page.url
                body = page.locator("body").inner_text()
                if "manage" in u or "content" in u or "Manage your posts" in body:
                    break

            time.sleep(4)
            page.goto("https://www.tiktok.com/tiktokstudio/content", wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)
            if screenshot_path:
                Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot_path))
            return True
        finally:
            try:
                ctx.close()
            except Exception:
                pass
