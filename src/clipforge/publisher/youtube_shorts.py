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


def _check_youtube_upload_errors(page) -> str | None:
    """Detect explicit YouTube Studio upload rejection/limit messages so users see exact cause."""
    try:
        body_low = page.locator("body").inner_text(timeout=800).lower()
    except Exception:
        return None
    checks = (
        ("daily upload limit reached", "YouTube Daily upload limit reached for this channel — wait 24h or verify your account in YouTube Studio."),
        ("reached the maximum number of videos", "YouTube Daily upload limit reached for this channel."),
        ("verify your account", "YouTube requires account/phone verification in YouTube Studio before uploading more videos."),
        ("processing abandoned", "YouTube returned 'Processing abandoned' — re-render the clip or check format."),
        ("oops, something went wrong", "YouTube Studio returned 'Oops, something went wrong' (expired auth session) — click Reset & Re-Login in Tab 4."),
        ("you must be signed in", "YouTube Studio session expired — click Reset & Re-Login in Tab 4."),
    )
    for needle, msg in checks:
        if needle in body_low:
            return msg
    return None


def _dismiss_publish_confirm_dialogs(page) -> None:
    for sel in (
        "ytcp-confirmation-dialog #confirm-button",
        "ytcp-button:has-text('Publish anyway')",
        "button:has-text('Publish anyway')",
        "ytcp-button:has-text('Got it')",
        "button:has-text('Got it')",
    ):
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=700):
                el.click(force=True)
                time.sleep(1.2)
        except Exception:
            pass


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
            file_input.set_input_files(str(vid), timeout=45000)

            # Explicitly wait up to 120s for the Upload Details wizard (large 1GB+ full videos need extra time!)
            wizard_ready = False
            for _ in range(120):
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
                    if "too long" in body_low or "longer than 15 minutes" in body_low:
                        raise RuntimeError(
                            "Your YouTube channel requires phone verification to upload videos longer than 15 minutes."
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
                if screenshot_path:
                    try:
                        Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(Path(screenshot_path).with_name("yt_debug_fail.png")))
                    except Exception:
                        pass
                raise RuntimeError("YouTube upload details dialog did not appear within 120s after selecting video file.")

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
            # Dismiss hashtag autocomplete dropdown SAFELY without pressing Escape!
            # (Bare Escape inside YouTube Studio closes the entire Upload Dialog into a minimized Draft toast!)
            try:
                page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }")
                dlg_hdr = page.locator("ytcp-uploads-dialog #dialog-title, ytcp-uploads-dialog h1").first
                if dlg_hdr.is_visible(timeout=1200):
                    dlg_hdr.click(force=True)
                time.sleep(0.35)
            except Exception:
                pass

            # Select "No, it's not made for kids" (required before Next enables!)
            for kids_sel in (
                "tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']",
                "tp-yt-paper-radio-button[name='NOT_MADE_FOR_KIDS']",
                "[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']",
                "tp-yt-paper-radio-button:has-text(\"No, it's not made for kids\")",
            ):
                try:
                    kids_radio = page.locator(kids_sel).first
                    if kids_radio.count() > 0:
                        kids_radio.scroll_into_view_if_needed(timeout=3000)
                        if kids_radio.get_attribute("aria-checked") != "true":
                            kids_radio.click(force=True)
                            time.sleep(0.8)
                        break
                except Exception:
                    continue

            err_msg = _check_youtube_upload_errors(page)
            if err_msg:
                raise RuntimeError(err_msg)

            # Advance cleanly through Details -> Video elements -> Checks -> Visibility
            for _ in range(8):
                err_msg = _check_youtube_upload_errors(page)
                if err_msg:
                    raise RuntimeError(err_msg)
                try:
                    pub_check = page.locator("tp-yt-paper-radio-button[name='PUBLIC'], [name='PUBLIC']").first
                    if pub_check.is_visible(timeout=700):
                        break
                except Exception:
                    pass
                try:
                    nxt = page.locator("#next-button").first
                    if nxt.is_visible(timeout=1500):
                        for _w in range(6):
                            if nxt.get_attribute("aria-disabled") != "true":
                                break
                            time.sleep(0.8)
                        nxt.click(force=True)
                        time.sleep(1.8)
                except Exception:
                    pass

            # Fallback: if the upload dialog got minimized into the bottom-right toast, reopen it!
            try:
                if page.locator("ytcp-uploads-dialog").count() == 0 or not page.locator("ytcp-uploads-dialog").first.is_visible(timeout=1000):
                    toast_item = page.locator("ytcp-uploads-still-processing-dialog a, ytcp-multi-progress-monitor .progress-label, :text('Edit draft')").first
                    if toast_item.is_visible(timeout=1500):
                        toast_item.click(force=True)
                        time.sleep(2.0)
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
                pub_radio.wait_for(state="visible", timeout=20000)
                pub_radio.scroll_into_view_if_needed(timeout=3000)
                if pub_radio.get_attribute("aria-checked") != "true":
                    pub_radio.click(force=True)
                time.sleep(1.5)

                done_btn = page.locator("#done-button").first
                done_btn.wait_for(state="visible", timeout=20000)
                for _ in range(20):
                    if done_btn.get_attribute("aria-disabled") != "true":
                        break
                    err_msg = _check_youtube_upload_errors(page)
                    if err_msg:
                        raise RuntimeError(err_msg)
                    time.sleep(1.0)
                done_btn.click(force=True, timeout=15000)
            except Exception as exc:
                err_msg = _check_youtube_upload_errors(page)
                if screenshot_path:
                    try:
                        Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(Path(screenshot_path).with_name("yt_debug_fail.png")))
                    except Exception:
                        pass
                raise RuntimeError(err_msg or f"Could not finalize Public publish on YouTube Studio: {exc}")

            # Wait up to 10 mins for slow uploads to reach 100%, auto-confirming "Publish anyway" dialogs!
            publish_confirmed = False
            for tick in range(240):
                time.sleep(2.5)
                _dismiss_publish_confirm_dialogs(page)
                err_msg = _check_youtube_upload_errors(page)
                if err_msg:
                    raise RuntimeError(err_msg)
                try:
                    body = page.locator("body").inner_text(timeout=2000)
                except Exception:
                    continue
                low = body.lower()
                # Confirmed final states (handles both "Video published" and "Upload complete ... Processing will begin shortly")
                if any(
                    k in low
                    for k in (
                        "video published",
                        "upload complete",
                        "checks complete. no issues",
                        "processing will begin shortly",
                        "processing sd",
                        "your video is processing",
                    )
                ):
                    publish_confirmed = True
                    break
                # Still actively uploading -> keep waiting cleanly!
                if "uploading" in low or "%" in low and "upload" in low:
                    continue
                # If upload dialog completely closed after clicking Publish, treat as submitted
                try:
                    if tick >= 3 and page.locator("ytcp-uploads-dialog #done-button").count() == 0:
                        publish_confirmed = True
                        break
                except Exception:
                    pass

            if not publish_confirmed:
                if screenshot_path:
                    try:
                        Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(Path(screenshot_path).with_name("yt_debug_fail.png")))
                    except Exception:
                        pass
                raise RuntimeError(
                    "YouTube upload started but did not finish processing within timeout. "
                    "Check your internet speed or click Upload YT + TikTok again."
                )

            time.sleep(2.5)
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
