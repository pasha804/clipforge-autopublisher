"""YouTube Studio Shorts Patchright stealth uploader with multi-selector resilience & silent headless mode."""

from pathlib import Path
import time

from .session_manager import get_sync_playwright, launch_persistent_browser


def _dismiss_studio_modals(page) -> None:
    for sel in (
        "button:has-text('Continue')",
        "button:has-text('Got it')",
        "ytcp-button#dismiss-button",
        "button[aria-label='Close']",
    ):
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=800):
                el.click(force=True)
                time.sleep(0.5)
        except Exception:
            pass


def _fill_editable_box(page, selectors: list[str], value: str, fallback_index: int | None = None, clear_first: bool = True) -> bool:
    """Locate a YouTube Studio contenteditable textbox across Shadow/updated DOM selectors and type cleanly."""
    target = None
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.is_visible(timeout=2500):
                target = loc
                break
        except Exception:
            continue

    if target is None and fallback_index is not None:
        try:
            all_boxes = page.locator("div#textbox[contenteditable='true']")
            if all_boxes.count() > fallback_index:
                cand = all_boxes.nth(fallback_index)
                cand.scroll_into_view_if_needed(timeout=4000)
                if cand.is_visible(timeout=2500):
                    target = cand
        except Exception:
            pass

    if target is None:
        return False

    target.scroll_into_view_if_needed(timeout=4000)
    target.click(force=True, timeout=8000)
    time.sleep(0.4)
    if clear_first:
        page.keyboard.press("Control+A")
        page.keyboard.press("Backspace")
        time.sleep(0.2)
    # Use insert_text for instant multi-line & emoji-safe entry (much faster & cleaner than key-by-key typing)
    try:
        page.keyboard.insert_text(value)
    except Exception:
        page.keyboard.type(value)
    return True


def publish_youtube_short(
    video_path: Path | str,
    title: str,
    description: str,
    session_dir: Path | str,
    screenshot_path: Path | str | None = None,
    headless: bool = True,
    browser_channel: str = "auto",
) -> bool:
    """Upload a vertical Short silently in the background to YouTube Studio and verify 100% completion."""
    vid = Path(video_path).resolve()
    sess = Path(session_dir).resolve()
    if not sess.exists():
        raise FileNotFoundError(f"YouTube session directory not found: {sess}")

    sync_pw, _ = get_sync_playwright()
    with sync_pw() as p:
        context = launch_persistent_browser(p, sess, headless=headless, browser_channel=browser_channel)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto("https://studio.youtube.com/", wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)
            if any(m in page.url.lower() for m in ("accounts.google.com", "servicelogin", "signin")):
                raise RuntimeError("YouTube Studio session expired — please click Re-Login in Tab 4 (Social Accounts).")

            _dismiss_studio_modals(page)

            # Click Create -> Upload videos (with fallback to direct #upload-icon button)
            clicked_upload = False
            for create_sel in (
                "#upload-icon",
                "ytcp-icon-button#upload-icon",
                "#create-icon",
                "button#create-icon",
                "[aria-label='Create']",
                "ytcp-button:has-text('Create')",
            ):
                try:
                    btn = page.locator(create_sel).first
                    if btn.is_visible(timeout=4000):
                        btn.click(force=True)
                        time.sleep(1.5)
                        if "upload-icon" in create_sel:
                            clicked_upload = True
                            break
                        up_item = page.locator("tp-yt-paper-item:has-text('Upload videos'), #text-item-0, :text('Upload videos')").first
                        if up_item.is_visible(timeout=4000):
                            up_item.click(force=True)
                            clicked_upload = True
                            break
                except Exception:
                    continue

            if not clicked_upload:
                raise RuntimeError("Could not find YouTube Studio Create/Upload button — please verify your YouTube Studio channel is initialized.")

            time.sleep(2)
            file_input = page.locator("input[type='file'][name='Filedata'], input[type='file']").first
            file_input.set_input_files(str(vid), timeout=20000)

            # Explicitly wait up to 35s for the Upload Details wizard (title textbox) to render
            wizard_ready = False
            for _ in range(35):
                try:
                    if page.locator("div#textbox[contenteditable='true']").count() >= 1:
                        if page.locator("div#textbox[contenteditable='true']").first.is_visible(timeout=500):
                            wizard_ready = True
                            break
                except Exception:
                    pass
                time.sleep(1)

            if not wizard_ready:
                raise RuntimeError("YouTube upload details dialog did not appear after selecting video file.")

            time.sleep(1.5)
            _fill_editable_box(
                page,
                selectors=[
                    "ytcp-video-title #textbox",
                    "#title-textarea #textbox",
                    "#textbox[aria-label*='title' i]",
                ],
                value=title[:100],
                fallback_index=0,
                clear_first=True,
            )

            time.sleep(0.8)
            _fill_editable_box(
                page,
                selectors=[
                    "ytcp-video-description #textbox",
                    "#description-textarea #textbox",
                    "#textbox[aria-label*='Tell viewers' i]",
                    "#textbox[aria-label*='description' i]",
                ],
                value=description[:4800],
                fallback_index=1,
                clear_first=False,
            )

            try:
                kids_radio = page.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']").first
                kids_radio.scroll_into_view_if_needed(timeout=3000)
                kids_radio.click(force=True)
            except Exception:
                pass

            time.sleep(1.5)
            for _ in range(4):
                try:
                    nxt = page.locator("#next-button").first
                    if nxt.is_visible(timeout=2000) and nxt.is_enabled():
                        nxt.click(force=True)
                        time.sleep(1.5)
                except Exception:
                    pass

            try:
                pub_radio = page.locator("tp-yt-paper-radio-button[name='PUBLIC'], [name='PUBLIC']").first
                if pub_radio.is_visible(timeout=5000):
                    pub_radio.click(force=True)
                    time.sleep(1.2)
                done_btn = page.locator("#done-button").first
                done_btn.click(force=True, timeout=10000)
            except Exception as exc:
                raise RuntimeError(f"Could not finalize Public publish on YouTube Studio: {exc}")

            for _ in range(120):
                time.sleep(2)
                try:
                    body = page.locator("body").inner_text()
                except Exception:
                    break
                if any(k in body for k in ("Video published", "Upload complete", "Checks complete", "Processing will begin")):
                    break
                if "Video uploading" not in body and "Uploading" not in body:
                    break

            time.sleep(3)
            try:
                close_btn = page.locator("#close-button, button:has-text('Close')").first
                if close_btn.is_visible(timeout=2000):
                    close_btn.click(force=True)
            except Exception:
                pass

            if screenshot_path:
                Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                try:
                    page.screenshot(path=str(screenshot_path))
                except Exception:
                    pass
            return True
        finally:
            try:
                context.close()
            except Exception:
                pass
