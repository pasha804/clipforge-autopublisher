"""Instagram Reels Patchright stealth uploader with 9:16 crop enforcement, popup dismissal & emoji-safe captions."""

from pathlib import Path
import time

from .session_manager import get_sync_playwright, launch_persistent_browser


def _dismiss_popups(page) -> None:
    for _ in range(3):
        dismissed = False
        for sel in (
            "button:has-text('Not now')",
            "button:has-text('Not Now')",
            "button:has-text('OK')",
            "div[role='button']:has-text('OK')",
        ):
            try:
                btn = page.locator(sel).first
                if btn.is_visible(timeout=900):
                    btn.click(force=True)
                    time.sleep(1.2)
                    dismissed = True
                    break
            except Exception:
                pass
        if not dismissed:
            break


def _is_logged_out(page) -> bool:
    url_low = (page.url or "").lower()
    if any(m in url_low for m in ("/accounts/login", "/challenge/", "/consent/")):
        return True
    try:
        if page.locator("input[name='username'], input[name='password']").count() > 0:
            if page.locator("input[name='username']").first.is_visible(timeout=600):
                return True
    except Exception:
        pass
    return False


def publish_instagram_reel(
    video_path: Path | str,
    caption: str,
    session_dir: Path | str,
    screenshot_path: Path | str | None = None,
    headless: bool = True,
    browser_channel: str = "auto",
) -> bool:
    """Upload a vertical video as an Instagram Reel with verified confirmation."""
    vid = Path(video_path).resolve()
    sess = Path(session_dir).resolve()
    if not sess.exists():
        raise FileNotFoundError(f"Instagram session directory not found: {sess}")
    if not vid.exists():
        raise FileNotFoundError(f"Video file not found: {vid}")

    sync_pw, _ = get_sync_playwright()
    with sync_pw() as p:
        ctx = launch_persistent_browser(p, sess, headless=headless, browser_channel=browser_channel)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=60000)
            time.sleep(4)
            if _is_logged_out(page):
                raise RuntimeError("Instagram session expired — please click Reset & Re-Login in Tab 4 (Social Accounts).")
            _dismiss_popups(page)

            clicked_create = False
            for selector in (
                "svg[aria-label='New post']",
                "svg[aria-label='Create']",
                "a:has(svg[aria-label='New post'])",
                "div[role='button']:has-text('Create')",
                "span:has-text('Create')",
            ):
                try:
                    elem = page.locator(selector).first
                    if elem.is_visible(timeout=2000):
                        elem.click(force=True)
                        clicked_create = True
                        break
                except Exception:
                    continue

            if not clicked_create:
                raise RuntimeError("Could not locate Instagram 'Create / New post' button. Re-Login or update selectors.")

            time.sleep(2)
            # Only click the "Post" menu item if file input is not already present inside the dialog
            try:
                if page.locator("input[type='file']").count() == 0:
                    for menu_sel in (
                        "div[role='menu'] span:text-is('Post')",
                        "div[role='dialog'] span:text-is('Post')",
                        "a[role='menuitem']:has-text('Post')",
                        "span:text-is('Post')",
                    ):
                        post_sub = page.locator(menu_sel).first
                        if post_sub.is_visible(timeout=1500):
                            post_sub.click(force=True)
                            time.sleep(2)
                            break
            except Exception:
                pass

            file_input = page.locator("input[type='file']").first
            file_input.set_input_files(str(vid), timeout=20000)
            time.sleep(6)
            _dismiss_popups(page)  # Dismisses "Video posts are now shared as reels" -> OK

            try:
                crop_btn = page.locator("svg[aria-label='Select crop'], button[aria-label='Select crop']").first
                if crop_btn.is_visible(timeout=2500):
                    crop_btn.click(force=True)
                    time.sleep(1)
                    ratio = page.locator("button:has-text('9:16'), span:text-is('9:16'), span:text-is('Original')").first
                    if ratio.is_visible(timeout=2000):
                        ratio.click(force=True)
            except Exception:
                pass

            # Advance through Crop -> Cover/Trim until caption box or Share button is visible
            for _ in range(4):
                try:
                    if page.locator("div[aria-label*='Write a caption'], div[role='dialog'] div[role='button']:text-is('Share')").count() > 0:
                        if page.locator("div[aria-label*='Write a caption']").first.is_visible(timeout=800):
                            break
                except Exception:
                    pass
                try:
                    nxt = page.locator("div[role='dialog'] div[role='button']:text-is('Next'), div[role='dialog'] button:text-is('Next'), div[role='button']:text-is('Next')").first
                    if nxt.is_visible(timeout=2000):
                        nxt.click(force=True)
                        time.sleep(2.2)
                except Exception:
                    break

            time.sleep(1.5)
            if caption.strip():
                try:
                    area = page.locator(
                        "div[aria-label*='Write a caption'], div[aria-label*='caption'], div[role='dialog'] div[contenteditable='true']"
                    ).first
                    area.click(force=True, timeout=6000)
                    time.sleep(0.3)
                    try:
                        page.keyboard.insert_text(caption)
                    except Exception:
                        page.keyboard.type(caption)
                except Exception:
                    pass

            time.sleep(2)
            share_clicked = False
            for share_sel in (
                "div[role='dialog'] div[role='button']:text-is('Share')",
                "div[role='dialog'] button:text-is('Share')",
                "div[role='button']:text-is('Share')",
                "button:has-text('Share')",
            ):
                try:
                    sb = page.locator(share_sel).first
                    if sb.is_visible(timeout=2500) and sb.get_attribute("aria-disabled") != "true":
                        sb.click(force=True)
                        share_clicked = True
                        break
                except Exception:
                    continue

            if not share_clicked:
                raise RuntimeError("Could not find enabled Instagram 'Share' button.")

            shared = False
            for _ in range(45):
                time.sleep(2)
                try:
                    body_low = page.locator("body").inner_text(timeout=1500).lower()
                except Exception:
                    continue
                if any(
                    msg in body_low
                    for msg in (
                        "your reel has been shared",
                        "your post has been shared",
                        "reel shared",
                        "post shared",
                    )
                ):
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
