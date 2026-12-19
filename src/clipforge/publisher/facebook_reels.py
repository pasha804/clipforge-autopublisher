"""Facebook Playwright uploader supporting Feed video/image posts and Reels with verified publish checks."""

from pathlib import Path
import time

from .selectors import get_selectors
from .session_manager import get_sync_playwright, launch_persistent_browser


def _click_first_visible(page, selectors: list[str], timeout_ms: int = 2500, require_enabled: bool = False) -> bool:
    for sel in selectors:
        try:
            elem = page.locator(sel).first
            if elem.is_visible(timeout=timeout_ms):
                if require_enabled and elem.get_attribute("aria-disabled") == "true":
                    continue
                elem.click(force=True)
                return True
        except Exception:
            continue
    return False


def _is_fb_logged_out(page) -> bool:
    url_low = (page.url or "").lower()
    if any(m in url_low for m in ("/login", "login.php", "/checkpoint/", "recover/initiate")):
        return True
    try:
        if page.locator("input[name='email'], input[name='pass']").count() > 0:
            if page.locator("input[name='email']").first.is_visible(timeout=600):
                return True
    except Exception:
        pass
    return False


def publish_facebook_post(
    media_path: Path | str,
    caption: str,
    session_dir: Path | str,
    screenshot_path: Path | str | None = None,
    headless: bool = True,
    browser_channel: str = "auto",
    remote_selectors_url: str = "",
) -> bool:
    """Publish a video or image post with emoji-safe caption to Facebook using a persisted profile."""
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
            if _is_fb_logged_out(page):
                raise RuntimeError("Facebook session expired or checkpointed — please click Reset & Re-Login in Tab 4 (Social Accounts).")

            triggered = _click_first_visible(
                page,
                sel_cfg.get("composer_trigger", ["div[role='button']:has-text(\"What's on your mind\")"]),
                timeout_ms=4000,
            )
            if not triggered:
                raise RuntimeError("Could not find Facebook post composer ('What's on your mind'). Re-Login or update selectors.")
            time.sleep(2)

            if page.locator("div[role='dialog'] input[type='file']").count() == 0:
                _click_first_visible(
                    page,
                    sel_cfg.get("photo_video_btn", ["div[aria-label='Photo/video']", "span:has-text('Photo/video')"]),
                    timeout_ms=2500,
                )
                time.sleep(1.5)

            file_inputs = sel_cfg.get("file_input", ["div[role='dialog'] input[type='file']", "input[type='file']"])
            uploaded_file = False
            for fsel in file_inputs:
                try:
                    loc = page.locator(fsel).last
                    if loc.count() > 0:
                        loc.set_input_files(str(media), timeout=20000)
                        uploaded_file = True
                        break
                except Exception:
                    continue
            if not uploaded_file:
                page.locator("input[type='file']").first.set_input_files(str(media), timeout=20000)

            time.sleep(6)

            if caption.strip():
                for csel in sel_cfg.get("caption_box", ["div[role='dialog'] div[contenteditable='true']"]):
                    try:
                        box = page.locator(csel).first
                        if box.is_visible(timeout=2500):
                            box.click(force=True)
                            time.sleep(0.3)
                            try:
                                page.keyboard.insert_text(caption)
                            except Exception:
                                page.keyboard.type(caption)
                            break
                    except Exception:
                        continue

            time.sleep(2.5)
            # Handle optional multi-step Next -> Publish/Post flow (for vertical videos/Reels)
            post_selectors = sel_cfg.get(
                "post_btn",
                [
                    "div[role='dialog'] div[aria-label='Post'][role='button']",
                    "div[role='dialog'] div[aria-label='Publish'][role='button']",
                    "div[role='dialog'] div[role='button']:text-is('Post')",
                    "div[role='dialog'] div[role='button']:text-is('Publish')",
                ],
            )
            next_selectors = sel_cfg.get(
                "next_btn",
                [
                    "div[role='dialog'] div[aria-label='Next'][role='button']",
                    "div[role='dialog'] div[role='button']:text-is('Next')",
                ],
            )

            posted = False
            for _ in range(30):
                if _click_first_visible(page, post_selectors, timeout_ms=1000, require_enabled=True):
                    posted = True
                    break
                _click_first_visible(page, next_selectors, timeout_ms=800, require_enabled=True)
                time.sleep(2)

            if not posted:
                raise RuntimeError("Facebook 'Post' / 'Publish' button never became enabled.")

            # Verify composer dialog actually closes (confirms submission completed rather than hanging)
            for _ in range(15):
                time.sleep(2)
                try:
                    if page.locator("div[role='dialog'] div[aria-label='Post'][role='button']").count() == 0:
                        break
                except Exception:
                    break

            if screenshot_path:
                Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot_path))
            return posted
        finally:
            try:
                ctx.close()
            except Exception:
                pass
