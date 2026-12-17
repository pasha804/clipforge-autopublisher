"""Facebook Playwright uploader supporting Feed video/image posts and Reels with captions."""

from pathlib import Path
import time

from .selectors import get_selectors
from .session_manager import get_sync_playwright, launch_persistent_browser


def _click_first_visible(page, selectors: list[str], timeout_ms: int = 2500) -> bool:
    for sel in selectors:
        try:
            elem = page.locator(sel).first
            if elem.is_visible(timeout=timeout_ms):
                elem.click(force=True)
                return True
        except Exception:
            continue
    return False


def publish_facebook_post(
    media_path: Path | str,
    caption: str,
    session_dir: Path | str,
    screenshot_path: Path | str | None = None,
    headless: bool = False,
    browser_channel: str = "auto",
    remote_selectors_url: str = "",
) -> bool:
    """Publish a video or image post with caption to Facebook using a persisted profile."""
    media = Path(media_path).resolve()
    sess = Path(session_dir).resolve()
    if not sess.exists():
        raise FileNotFoundError(f"Facebook session directory not found: {sess}")
    if not media.exists():
        raise FileNotFoundError(f"Media file not found: {media}")

    sel_cfg = get_selectors("facebook", remote_url=remote_selectors_url)

    sync_pw, _ = get_sync_playwright()
    with sync_pw() as p:
        ctx = launch_persistent_browser(p, sess, headless=headless, browser_channel=browser_channel)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(sel_cfg.get("home_url", "https://www.facebook.com/"), wait_until="domcontentloaded", timeout=60000)
            time.sleep(4)
            if any(m in page.url.lower() for m in ("/login", "login.php")):
                raise RuntimeError("Facebook session expired — please click Re-Login in Tab 4 (Social Accounts).")

            _click_first_visible(
                page,
                sel_cfg.get("composer_trigger", ["div[role='button']:has-text(\"What's on your mind\")"]),
                timeout_ms=4000,
            )
            time.sleep(2)
            _click_first_visible(
                page,
                sel_cfg.get("photo_video_btn", ["div[aria-label='Photo/video']", "span:has-text('Photo/video')"]),
                timeout_ms=2500,
            )
            time.sleep(1.5)

            file_inputs = sel_cfg.get("file_input", ["input[type='file']"])
            uploaded_file = False
            for fsel in file_inputs:
                try:
                    loc = page.locator(fsel).last
                    loc.set_input_files(str(media))
                    uploaded_file = True
                    break
                except Exception:
                    continue
            if not uploaded_file:
                page.locator("input[type='file']").first.set_input_files(str(media))

            time.sleep(6)

            if caption.strip():
                for csel in sel_cfg.get("caption_box", ["div[role='dialog'] div[contenteditable='true']"]):
                    try:
                        box = page.locator(csel).first
                        if box.is_visible(timeout=2500):
                            box.click(force=True)
                            page.keyboard.type(caption)
                            break
                    except Exception:
                        continue

            time.sleep(3)
            _click_first_visible(page, sel_cfg.get("next_btn", []), timeout_ms=2000)
            time.sleep(2)

            post_selectors = sel_cfg.get(
                "post_btn",
                ["div[aria-label='Post'][role='button']", "button:has-text('Post')"],
            )
            posted = False
            for _ in range(25):
                if _click_first_visible(page, post_selectors, timeout_ms=1500):
                    posted = True
                    break
                time.sleep(2)

            time.sleep(6)
            if screenshot_path:
                Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot_path))
            return posted
        finally:
            try:
                ctx.close()
            except Exception:
                pass
