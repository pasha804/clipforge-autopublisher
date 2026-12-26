"""TikTok Creator Studio Patchright uploader with strict real-post verification (zero false positives)."""

from pathlib import Path
import re
import time

from .session_manager import get_sync_playwright, launch_persistent_browser


def parse_tiktok_posts_count(body_text: str) -> int | None:
    """Extract numeric Posts count from TikTok Studio Content page header (e.g. 'Posts 20' -> 20)."""
    m = re.search(r"\bPosts\s+(\d+)\b", body_text or "", flags=re.I)
    return int(m.group(1)) if m else None


def verify_tiktok_post_landed(
    before_count: int | None,
    after_count: int | None,
    after_body: str,
    caption: str,
    filename_stem: str = "",
) -> bool:
    """Return True ONLY when TikTok Studio genuinely shows the newly uploaded post."""
    if before_count is not None and after_count is not None and after_count > before_count:
        return True
    low_body = (after_body or "").lower()
    cap_clean = re.sub(r"\s+", " ", (caption or "")).strip()
    snippet = cap_clean[:28].lower()
    # Only trust text match when baseline count was unavailable (otherwise stale duplicate caption could fool it)
    if before_count is None and snippet and len(snippet) >= 12 and snippet in low_body:
        return True
    if before_count is None and "just now" in low_body:
        return True
    return False


def publish_tiktok(
    video_path: Path | str,
    caption: str,
    session_dir: Path | str,
    screenshot_path: Path | str | None = None,
    headless: bool = True,
    browser_channel: str = "auto",
) -> bool:
    """Upload a 9:16 MP4 to TikTok Studio, verify upload REALLY landed in Posts, and return accurate status."""
    vid = Path(video_path).resolve()
    sess = Path(session_dir).resolve()
    if not sess.exists():
        raise FileNotFoundError(f"TikTok session directory not found: {sess}")
    if not vid.exists():
        raise FileNotFoundError(f"Video file not found: {vid}")

    # Pre-flight duration check: TikTok web uploader rejects/stalls on videos > 10 minutes
    try:
        from clipforge.editor.renderer import probe_video_info

        v_dur = float(probe_video_info(vid).get("duration") or 0.0)
        if v_dur > 605.0:
            raise RuntimeError(
                f"TikTok web uploader supports videos up to 10 minutes (this video is {v_dur/60:.1f} min). "
                "Use Mode 3 (Sequential Parts Splitter) to split it into TikTok-ready parts!"
            )
    except RuntimeError:
        raise
    except Exception:
        pass

    sync_pw, _ = get_sync_playwright()
    with sync_pw() as p:
        ctx = launch_persistent_browser(p, sess, headless=headless, browser_channel=browser_channel)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()

            # 1. Capture baseline Posts count BEFORE uploading so we can strictly verify publish succeeded!
            before_count: int | None = None
            try:
                page.goto("https://www.tiktok.com/tiktokstudio/content", wait_until="domcontentloaded", timeout=45000)
                time.sleep(3.5)
                if "/login" in page.url.lower():
                    raise RuntimeError("TikTok session expired — click Reset & Re-Login in Tab 4 (Social Accounts).")
                before_count = parse_tiktok_posts_count(page.locator("body").inner_text(timeout=4000))
            except RuntimeError:
                raise
            except Exception:
                before_count = None

            page.goto("https://www.tiktok.com/tiktokstudio/upload", wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)
            if "/login" in page.url.lower():
                raise RuntimeError("TikTok session expired — click Reset & Re-Login in Tab 4 (Social Accounts).")

            page.locator("input[type='file']").first.set_input_files(str(vid), timeout=30000)

            # Wait up to 75s in a retry loop for TikTok Studio to finish hydrating the upload editor!
            # (Real live diagnostic showed contenteditable=0 until T+16s even on a 30 MB clip!)
            if caption.strip():
                caption_set = False
                for _tick in range(38):
                    time.sleep(2.0)
                    # Dismiss tour/joyride/info popups that can overlay the editor
                    try:
                        page.evaluate(
                            "() => { const el = document.getElementById('react-joyride-portal'); "
                            "if (el) el.remove(); document.querySelectorAll('.react-joyride__overlay').forEach(e => e.remove()); }"
                        )
                    except Exception:
                        pass
                    for dismiss_sel in ("button:has-text('Got it')", "button:has-text('Not now')", "button:has-text('OK')"):
                        try:
                            db = page.locator(dismiss_sel).first
                            if db.is_visible(timeout=200):
                                db.click(force=True)
                        except Exception:
                            pass
                    if "/login" in page.url.lower():
                        raise RuntimeError("TikTok session expired — click Reset & Re-Login in Tab 4 (Social Accounts).")
                    for cap_sel in (
                        "div.public-DraftEditor-content[contenteditable='true']",
                        "div[contenteditable='true'][role='combobox']",
                        "[contenteditable='true']",
                    ):
                        try:
                            c_box = page.locator(cap_sel).first
                            if c_box.count() > 0 and c_box.is_visible(timeout=800):
                                c_box.scroll_into_view_if_needed(timeout=3000)
                                c_box.click(force=True)
                                time.sleep(0.4)
                                page.keyboard.press("Control+A")
                                page.keyboard.press("Backspace")
                                time.sleep(0.3)
                                try:
                                    page.keyboard.insert_text(caption.strip()[:2100])
                                except Exception:
                                    page.keyboard.type(caption.strip()[:2100])
                                try:
                                    page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }")
                                except Exception:
                                    pass
                                caption_set = True
                                break
                        except Exception:
                            continue
                    if caption_set:
                        break
                if not caption_set:
                    if screenshot_path:
                        Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                        try:
                            page.screenshot(path=str(Path(screenshot_path).with_name("tiktok_debug_fail.png")))
                        except Exception:
                            pass
                    raise RuntimeError(
                        "TikTok upload editor did not finish loading within 75s (caption box not visible). "
                        "Check your internet speed or tiktok_debug_fail.png and retry."
                    )

            # 2. Wait for video upload to finish AND Post button to be genuinely enabled (up to 5 min)
            post_btn = None
            for _ in range(150):
                time.sleep(2)
                try:
                    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    body_txt = page.locator("body").inner_text(timeout=2000)
                except Exception:
                    body_txt = ""
                for psel in (
                    "button[data-e2e='post_video_button']",
                    "button:text-is('Post')",
                    "button:has-text('Post')",
                ):
                    try:
                        cand = page.locator(psel).last
                        if cand.is_visible(timeout=600):
                            disabled_attr = cand.get_attribute("disabled")
                            aria_dis = cand.get_attribute("aria-disabled")
                            if disabled_attr is None and aria_dis != "true" and cand.is_enabled():
                                if any(k in body_txt for k in ("Uploaded", "Upload complete", "Replace", "Change video")) or psel.startswith("button[data-e2e"):
                                    post_btn = cand
                                    break
                    except Exception:
                        continue
                if post_btn is not None:
                    break

            if post_btn is None:
                if screenshot_path:
                    Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                    try:
                        page.screenshot(path=str(Path(screenshot_path).with_name(f"{Path(screenshot_path).stem}_fail.png")))
                    except Exception:
                        pass
                raise RuntimeError("TikTok 'Post' button stayed disabled or upload never finished.")

            time.sleep(1.5)
            post_btn.scroll_into_view_if_needed(timeout=3000)
            post_btn.click(force=True)
            time.sleep(3)

            # Confirm any TikTok modal ("Post now", "Continue to post?", "Confirm")
            for _ in range(12):
                for confirm_sel in (
                    "button:has-text('Post now')",
                    "button:has-text('Continue to post')",
                    "button:has-text('Confirm')",
                ):
                    try:
                        btn = page.locator(confirm_sel).first
                        if btn.is_visible(timeout=500):
                            btn.click(force=True)
                            time.sleep(2)
                    except Exception:
                        pass
                cur_u = page.url.lower()
                if "manage" in cur_u or "/content" in cur_u:
                    break
                time.sleep(1.5)

            # 3. STRICT REAL VERIFICATION on TikTok Studio Content page
            time.sleep(4)
            page.goto("https://www.tiktok.com/tiktokstudio/content", wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)
            after_body = ""
            try:
                after_body = page.locator("body").inner_text(timeout=4000)
            except Exception:
                pass
            after_count = parse_tiktok_posts_count(after_body)

            if screenshot_path:
                Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                try:
                    page.screenshot(path=str(screenshot_path))
                except Exception:
                    pass

            landed = verify_tiktok_post_landed(before_count, after_count, after_body, caption, vid.stem)
            if not landed:
                # Extra verification reload for slower connections where TikTok Studio indexes Posts a few seconds late
                time.sleep(8)
                try:
                    page.goto("https://www.tiktok.com/tiktokstudio/content", wait_until="domcontentloaded", timeout=45000)
                    time.sleep(4)
                    after_body = page.locator("body").inner_text(timeout=4000)
                    after_count = parse_tiktok_posts_count(after_body)
                    if screenshot_path:
                        page.screenshot(path=str(screenshot_path))
                    landed = verify_tiktok_post_landed(before_count, after_count, after_body, caption, vid.stem)
                except Exception:
                    pass
            if not landed:
                raise RuntimeError(
                    f"TikTok did NOT confirm new post (Posts count stayed {before_count} -> {after_count}). "
                    "Check TikTok Studio for content-check / CAPTCHA / login prompt and retry."
                )
            return True
        finally:
            try:
                ctx.close()
            except Exception:
                pass
