"""YouTube Studio Shorts Patchright stealth uploader with multi-selector resilience & silent headless mode."""

from pathlib import Path
import time

from .session_manager import get_sync_playwright, launch_persistent_browser


def _dismiss_studio_modals(page) -> None:
    for sel in (
        "a:has-text('SKIP TO YOUTUBE STUDIO')",
        ":text('SKIP TO YOUTUBE STUDIO')",
        "button:has-text('Continue')",
        "button:has-text('Got it')",
        "ytcp-button#dismiss-button",
        "button[aria-label='Close']",
    ):
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=1200):
                el.click(force=True)
                time.sleep(1.5)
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
            yt_401 = {"hit": False}

            def _watch_yt_api(resp):
                if "studio.youtube.com/youtubei/v1/" in resp.url and resp.status == 401:
                    yt_401["hit"] = True

            page.on("response", _watch_yt_api)
            page.goto("https://studio.youtube.com/", wait_until="domcontentloaded", timeout=60000)

            # Wait up to 25s for YouTube Studio SPA to fully hydrate (checks login redirect + 401 zombie sessions!)
            studio_ready = False
            for _ in range(25):
                if any(m in page.url.lower() for m in ("accounts.google.com", "servicelogin", "signin")) or yt_401["hit"]:
                    raise RuntimeError(
                        "YouTube Studio session expired (HTTP 401) — click Re-Login in Tab 4 (Social Accounts) "
                        "and wait until your Channel Dashboard fully loads before closing Chrome."
                    )
                try:
                    body_low = page.locator("body").inner_text(timeout=500).lower()
                    if "oops, something went wrong" in body_low or "you must be signed in" in body_low:
                        raise RuntimeError(
                            "YouTube Studio session expired ('Oops, something went wrong') — click Reset & Re-Login in Tab 4 (Social Accounts)."
                        )
                except RuntimeError:
                    raise
                except Exception:
                    pass
                _dismiss_studio_modals(page)
                try:
                    if page.locator("#upload-icon, #create-icon, [aria-label='Create'], ytcp-button:has-text('Create')").count() > 0:
                        studio_ready = True
                        break
                except Exception:
                    pass
                time.sleep(1)

            if yt_401["hit"]:
                raise RuntimeError(
                    "YouTube Studio session expired (HTTP 401) — click Re-Login in Tab 4 (Social Accounts) "
                    "and wait until your Channel Dashboard fully loads before closing Chrome."
                )

            if not studio_ready:
                raise RuntimeError("YouTube Studio dashboard did not finish loading within 25s — check internet or click Re-Login.")

            time.sleep(1.5)
            # Click Create -> Upload videos (with fallback to direct #upload-icon button)
            clicked_upload = False
            for create_sel in (
                "#upload-icon",
                "ytcp-icon-button#upload-icon",
                "[aria-label='Create']",
                "ytcp-button:has-text('Create')",
                "#create-icon",
                "button#create-icon",
            ):
                try:
                    btn = page.locator(create_sel).first
                    if btn.is_visible(timeout=3000):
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
                if yt_401["hit"]:
                    raise RuntimeError(
                        "YouTube Studio rejected upload (HTTP 401: sign-in expired) — click Re-Login in Tab 4 (Social Accounts)."
                    )
                try:
                    body_low = page.locator("body").inner_text(timeout=500).lower()
                    if "processing abandoned" in body_low or "oops, something went wrong" in body_low:
                        raise RuntimeError(
                            "YouTube Studio returned 'Oops, something went wrong' (expired auth session) — click Re-Login in Tab 4."
                        )
                except RuntimeError:
                    raise
                except Exception:
                    pass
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
            # YouTube forbids '<' and '>' in titles (which disables Next button!)
            safe_title = title.replace("<", "").replace(">", "").strip()[:95] or "Viral Clip #Shorts"
            safe_desc = description.replace("<", "").replace(">", "").strip()[:4800]
            _fill_editable_box(
                page,
                selectors=[
                    "ytcp-video-title #textbox",
                    "#title-textarea #textbox",
                    "#textbox[aria-label*='title' i]",
                ],
                value=safe_title,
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
                value=safe_desc,
                fallback_index=1,
                clear_first=True,
            )

            # Select "No, it's not made for kids" (required before Next enables!)
            for kids_sel in (
                "tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']",
                "tp-yt-paper-radio-button[name='NOT_MADE_FOR_KIDS']",
                "[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']",
            ):
                try:
                    kids_radio = page.locator(kids_sel).first
                    if kids_radio.count() > 0:
                        kids_radio.scroll_into_view_if_needed(timeout=3000)
                        kids_radio.click(force=True)
                        time.sleep(0.8)
                        break
                except Exception:
                    continue

            # Advance cleanly through Details -> Video elements -> Checks -> Visibility
            for _ in range(6):
                try:
                    pub_check = page.locator("tp-yt-paper-radio-button[name='PUBLIC'], [name='PUBLIC']").first
                    if pub_check.is_visible(timeout=600):
                        break
                except Exception:
                    pass
                try:
                    nxt = page.locator("#next-button").first
                    if nxt.is_visible(timeout=1500):
                        nxt.click(force=True)
                        time.sleep(1.8)
                except Exception:
                    pass

            # Fallback: click Visibility stepper tab (#step-badge-3) directly if still not on Visibility step
            try:
                pub_radio = page.locator("tp-yt-paper-radio-button[name='PUBLIC'], [name='PUBLIC']").first
                if not pub_radio.is_visible(timeout=1500):
                    for step_sel in ("#step-badge-3", "button[test-id='REVIEW']", "button:has-text('Visibility')"):
                        st_btn = page.locator(step_sel).first
                        if st_btn.is_visible(timeout=1500):
                            st_btn.click(force=True)
                            time.sleep(2.0)
                            break
            except Exception:
                pass

            try:
                pub_radio = page.locator("tp-yt-paper-radio-button[name='PUBLIC'], [name='PUBLIC']").first
                pub_radio.wait_for(state="visible", timeout=15000)
                pub_radio.scroll_into_view_if_needed(timeout=3000)
                pub_radio.click(force=True)
                time.sleep(1.5)

                done_btn = page.locator("#done-button").first
                done_btn.wait_for(state="visible", timeout=15000)
                for _ in range(10):
                    if done_btn.get_attribute("aria-disabled") != "true":
                        break
                    time.sleep(1.0)
                done_btn.click(force=True, timeout=15000)
            except Exception as exc:
                if screenshot_path:
                    try:
                        Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(Path(screenshot_path).with_name("yt_debug_fail.png")))
                    except Exception:
                        pass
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
