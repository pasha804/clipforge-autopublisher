"""YouTube Studio Shorts Patchright stealth uploader with multi-selector resilience & silent headless mode."""

from pathlib import Path
import re
import time

from .session_manager import get_sync_playwright, launch_persistent_browser


def _sanitize_yt_title_and_desc(title: str, description: str) -> tuple[str, str]:
    """Strictly sanitize YouTube Studio title (<=95 chars, single line) and description (<=4800 chars)."""
    clean_title = re.sub(r"[\r\n]+", " ", str(title or "")).replace("<", "").replace(">", "")
    clean_title = re.sub(r"\s+", " ", clean_title).strip()
    if len(clean_title) > 95:
        cut = clean_title[:95].rsplit(" ", 1)[0].strip()
        clean_title = cut if len(cut) >= 40 else clean_title[:95].strip()
    if not clean_title:
        clean_title = "Viral Clip #Shorts"
    clean_desc = str(description or "").replace("<", "").replace(">", "").strip()[:4800]
    return clean_title, clean_desc


def _is_title_like_label(aria_label: str) -> bool:
    """Return True when an aria-label belongs to YouTube's Title box (which says 'describes your video'!)."""
    low = (aria_label or "").lower()
    if "tell viewers" in low:
        return False
    return "title" in low or "describes your video" in low


def _find_yt_textbox(page, kind: str, exclude_handle=None):
    """Find strictly distinct Title vs Description contenteditable boxes inside ytcp-uploads-dialog."""
    if kind == "title":
        selectors = [
            "ytcp-video-title div#textbox[contenteditable='true']",
            "#title-textarea div#textbox[contenteditable='true']",
            "ytcp-video-title [contenteditable='true']",
        ]
    else:
        selectors = [
            "ytcp-video-description div#textbox[contenteditable='true']",
            "#description-textarea div#textbox[contenteditable='true']",
            "ytcp-video-description [contenteditable='true']",
            "div#textbox[contenteditable='true'][aria-label*='Tell viewers' i]",
        ]

    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible(timeout=2000):
                handle = loc.element_handle(timeout=1500)
                if handle is None:
                    continue
                if kind == "description" and exclude_handle is not None:
                    same = page.evaluate("([a, b]) => a === b", [handle, exclude_handle])
                    if same:
                        continue
                return loc, handle
        except Exception:
            continue

    # Safe aria-label scan (NEVER lets Description land on 'Add a title that describes your video'!)
    try:
        all_boxes = page.locator("div#textbox[contenteditable='true']")
        cnt = all_boxes.count()
        for i in range(cnt):
            cand = all_boxes.nth(i)
            try:
                if not cand.is_visible(timeout=800):
                    continue
                lbl = str(cand.get_attribute("aria-label") or "")
                handle = cand.element_handle(timeout=1200)
                if handle is None:
                    continue
                if exclude_handle is not None:
                    same = page.evaluate("([a, b]) => a === b", [handle, exclude_handle])
                    if same:
                        continue
                if kind == "title" and (_is_title_like_label(lbl) or i == 0):
                    return cand, handle
                if kind == "description" and not _is_title_like_label(lbl):
                    return cand, handle
            except Exception:
                continue
    except Exception:
        pass
    return None, None


def _write_yt_box(page, loc, value: str, clear_first: bool = True) -> None:
    loc.scroll_into_view_if_needed(timeout=4000)
    loc.click(force=True, timeout=8000)
    time.sleep(0.35)
    if clear_first:
        try:
            loc.evaluate("el => { el.focus(); document.execCommand('selectAll', false, null); }")
            page.keyboard.press("Backspace")
        except Exception:
            page.keyboard.press("Control+A")
            page.keyboard.press("Backspace")
        time.sleep(0.2)
    try:
        page.keyboard.insert_text(value)
    except Exception:
        page.keyboard.type(value)
    time.sleep(0.2)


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
            safe_title, safe_desc = _sanitize_yt_title_and_desc(title, description)

            # Strictly fill TITLE and DESCRIPTION into DISTINCT DOM elements (NEVER overwrite Title with Description!)
            title_loc, title_handle = _find_yt_textbox(page, "title")
            if title_loc is not None:
                _write_yt_box(page, title_loc, safe_title, clear_first=True)
            else:
                _fill_editable_box(
                    page,
                    selectors=["ytcp-video-title #textbox", "#title-textarea #textbox"],
                    value=safe_title,
                    fallback_index=0,
                    clear_first=True,
                )

            time.sleep(0.7)
            desc_loc, _desc_handle = _find_yt_textbox(page, "description", exclude_handle=title_handle)
            if desc_loc is not None:
                _write_yt_box(page, desc_loc, safe_desc, clear_first=True)

            # Post-fill read-back guard: guarantee Title is NEVER >99 chars or polluted by description text!
            try:
                if title_loc is not None:
                    actual_title = str(title_loc.inner_text(timeout=1500) or "").strip()
                    polluted = (
                        not actual_title
                        or len(actual_title) > 99
                        or "\n" in actual_title
                        or (len(safe_desc) >= 25 and safe_desc[:25].lower() in actual_title.lower() and safe_desc[:25].lower() not in safe_title.lower())
                    )
                    if polluted:
                        _write_yt_box(page, title_loc, safe_title, clear_first=True)
            except Exception:
                pass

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
            # (Waits up to ~180s for slow connections while Checking/Uploading clears Next button)
            for _step_try in range(18):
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
                        for _w in range(10):
                            if nxt.get_attribute("aria-disabled") != "true":
                                break
                            time.sleep(1.0)
                        if nxt.get_attribute("aria-disabled") != "true":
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
