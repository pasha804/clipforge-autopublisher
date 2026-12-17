"""Instagram Reels Playwright uploader with 9:16 crop enforcement and popup dismissal."""

from pathlib import Path
import time

from .session_manager import get_sync_playwright, launch_persistent_browser


def _dismiss_popups(page) -> None:
    for _ in range(3):
        try:
            not_now = page.locator("button:has-text('Not now'), button:has-text('Not Now')").first
            if not_now.is_visible(timeout=1000):
                not_now.click()
                time.sleep(1.5)
        except Exception:
            pass


def publish_instagram_reel(
    video_path: Path | str,
    caption: str,
    session_dir: Path | str,
    screenshot_path: Path | str | None = None,
    headless: bool = False,
    browser_channel: str = "auto",
) -> bool:
    """Upload a vertical video as an Instagram Reel."""
    vid = Path(video_path).resolve()
    sess = Path(session_dir).resolve()
    if not sess.exists():
        raise FileNotFoundError(f"Instagram session directory not found: {sess}")

    sync_pw, _ = get_sync_playwright()
    with sync_pw() as p:
        ctx = launch_persistent_browser(p, sess, headless=headless, browser_channel=browser_channel)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=60000)
            time.sleep(4)
            if "/accounts/login" in page.url.lower():
                raise RuntimeError("Instagram session expired — please click Re-Login in Tab 4 (Social Accounts).")
            _dismiss_popups(page)

            for selector in [
                "svg[aria-label='New post']",
                "svg[aria-label='Create']",
                "span:has-text('Create')",
                "div[role='button']:has-text('Create')",
            ]:
                try:
                    elem = page.locator(selector).first
                    if elem.is_visible(timeout=2000):
                        elem.click()
                        break
                except Exception:
                    pass

            time.sleep(2)
            try:
                post_sub = page.locator("span:has-text('Post'), div:has-text('Post')").first
                if post_sub.is_visible(timeout=2000):
                    post_sub.click()
                    time.sleep(2)
            except Exception:
                pass

            page.locator("input[type='file']").first.set_input_files(str(vid))
            time.sleep(6)

            try:
                crop_btn = page.locator("svg[aria-label='Select crop'], button[aria-label='Select crop']").first
                if crop_btn.is_visible(timeout=2000):
                    crop_btn.click()
                    time.sleep(1)
                    ratio = page.locator("button:has-text('9:16'), span:has-text('9:16')").first
                    if ratio.is_visible(timeout=2000):
                        ratio.click()
            except Exception:
                pass

            for _ in range(2):
                time.sleep(2)
                try:
                    page.locator("div[role='button']:has-text('Next'), button:has-text('Next')").last.click()
                except Exception:
                    pass

            time.sleep(2)
            try:
                area = page.locator("div[aria-label*='Write a caption'], div[aria-label*='caption'], div[contenteditable='true']").first
                area.click()
                page.keyboard.type(caption)
            except Exception:
                pass

            time.sleep(2)
            page.locator("div[role='button']:has-text('Share'), button:has-text('Share')").last.click()

            shared = False
            for _ in range(25):
                time.sleep(2)
                body = page.locator("body").inner_text()
                if "Your reel has been shared" in body or "Your post has been shared" in body:
                    shared = True
                    break

            if screenshot_path:
                Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot_path))
            return shared
        finally:
            try:
                ctx.close()
            except Exception:
                pass
