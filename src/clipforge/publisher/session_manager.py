"""Stealth persistent browser session manager (Patchright-first) for YouTube, TikTok, Instagram, and Facebook."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import threading
import time
from typing import Callable


_PLATFORM_LOCKS_GUARD = threading.Lock()
_PLATFORM_LOCKS: dict[str, threading.Lock] = {}


def _get_platform_lock(platform_key: str) -> threading.Lock:
    key = str(platform_key or "default").strip().lower()
    with _PLATFORM_LOCKS_GUARD:
        lk = _PLATFORM_LOCKS.get(key)
        if lk is None:
            lk = threading.Lock()
            _PLATFORM_LOCKS[key] = lk
        return lk


@contextmanager
def platform_browser_lock(platform_key: str, timeout: float = 120.0):
    """Serialize all Chromium launches on the same platform profile so Scheduler/Upload/Login never collide."""
    lk = _get_platform_lock(platform_key)
    acquired = lk.acquire(timeout=timeout)
    if not acquired:
        raise RuntimeError(
            f"{platform_key.title()} browser profile is currently busy with another upload or login window. "
            "Wait a few seconds and retry."
        )
    try:
        yield
    finally:
        lk.release()


def is_platform_browser_busy(platform_key: str) -> bool:
    """Non-blocking check whether a platform browser profile lock is currently held."""
    lk = _get_platform_lock(platform_key)
    if lk.acquire(blocking=False):
        lk.release()
        return False
    return True


def get_sync_playwright():
    """Prefer Patchright (anti-bot stealth + bundled driver) with seamless fallback to Playwright."""
    try:
        from patchright.sync_api import sync_playwright as _sp  # type: ignore

        return _sp, "patchright"
    except Exception:
        from playwright.sync_api import sync_playwright as _sp  # type: ignore

        return _sp, "playwright"


PLATFORMS = {
    "tiktok": {
        "url": "https://www.tiktok.com/login",
        "verify_url": "https://www.tiktok.com/tiktokstudio/upload",
        "name": "TikTok",
        "auth_cookies": {"sessionid", "sessionid_ss", "sid_tt", "uid_tt", "sid_guard"},
        "login_url_markers": ("/login", "login?"),
    },
    "instagram": {
        "url": "https://www.instagram.com/accounts/login/",
        "verify_url": "https://www.instagram.com/",
        "name": "Instagram",
        "auth_cookies": {"sessionid", "ds_user_id"},
        "login_url_markers": ("/accounts/login",),
    },
    "youtube": {
        "url": "https://studio.youtube.com",
        "login_url": "https://accounts.google.com/ServiceLogin?service=youtube&continue=https%3A%2F%2Fstudio.youtube.com%2F",
        "verify_url": "https://studio.youtube.com",
        "name": "YouTube Studio",
        "auth_cookies": {"SID", "SAPISID", "__Secure-3PSID", "__Secure-1PSID", "HSID", "LOGIN_INFO"},
        "login_url_markers": ("accounts.google.com", "ServiceLogin", "signin"),
    },
    "facebook": {
        "url": "https://www.facebook.com/",
        "verify_url": "https://www.facebook.com/",
        "name": "Facebook",
        "auth_cookies": {"c_user", "xs"},
        "login_url_markers": ("/login", "login.php"),
    },
}


def get_session_dir(sessions_root: Path | str, platform_key: str) -> Path:
    """Resolve and ensure the local session directory for a platform."""
    if platform_key not in PLATFORMS:
        raise ValueError(f"Unsupported platform '{platform_key}'. Choose from {list(PLATFORMS)}")
    path = Path(sessions_root) / platform_key
    path.mkdir(parents=True, exist_ok=True)
    return path


def has_authenticated_cookies(state_data: dict, platform_key: str) -> bool:
    """Verify whether a Playwright/Patchright storage_state contains genuine logged-in auth cookies."""
    info = PLATFORMS.get(platform_key)
    if not info:
        return False
    auth_names = info["auth_cookies"]
    cookies = state_data.get("cookies") or []
    for ck in cookies:
        name = str(ck.get("name") or "")
        val = str(ck.get("value") or "").strip()
        domain = str(ck.get("domain") or "").lower()
        if name in auth_names and val:
            # For YouTube, ensure auth cookie belongs to youtube.com (not half-finished google.com OAuth!)
            if platform_key == "youtube" and domain and "youtube.com" not in domain:
                continue
            return True
    return False


def is_platform_connected(sessions_root: Path | str, platform_key: str) -> bool:
    """Return True only when genuine persisted auth cookies exist (eliminates false-positive empty profiles)."""
    if platform_key not in PLATFORMS:
        return False
    root = Path(sessions_root)
    state_file = root / f"{platform_key}_state.json"
    if state_file.exists():
        try:
            data = json.loads(state_file.read_text(encoding="utf-8"))
            if has_authenticated_cookies(data, platform_key):
                return True
        except Exception:
            pass

    auth_meta = root / f"{platform_key}_auth.json"
    if auth_meta.exists():
        try:
            meta = json.loads(auth_meta.read_text(encoding="utf-8"))
            if meta.get("verified") is True:
                return True
        except Exception:
            pass

    return False


def get_account_metadata(sessions_root: Path | str, platform_key: str) -> dict:
    """Read saved auth verification metadata (last verified timestamp, engine) for UI display."""
    auth_meta = Path(sessions_root) / f"{platform_key}_auth.json"
    if auth_meta.exists():
        try:
            return json.loads(auth_meta.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


YOUTUBE_CREATOR_ENDPOINTS = (
    "/youtubei/v1/creator/get_channel_dashboard",
    "/youtubei/v1/creator/get_creator_channels",
    "/youtubei/v1/creator/get_creator_videos",
    "/youtubei/v1/creator/get_creator_communications",
    "/youtubei/v1/browse",
)


class YouTubeAuthTracker:
    """Strictly tracks authenticated YouTube Studio creator API health (ignores unauthenticated telemetry 200s)."""

    def __init__(self) -> None:
        self.got_401: bool = False
        self.creator_200_seen: bool = False
        self.last_status: int | None = None
        self.last_endpoint: str = ""

    @staticmethod
    def is_creator_endpoint(url: str) -> bool:
        low = (url or "").lower()
        if "studio.youtube.com" not in low:
            return False
        return any(ep in low for ep in YOUTUBE_CREATOR_ENDPOINTS)

    def record_response(self, url: str, status: int) -> None:
        if not self.is_creator_endpoint(url):
            return
        self.last_status = status
        self.last_endpoint = url.split("?")[0]
        if status in (401, 403):
            self.got_401 = True
            self.creator_200_seen = False
        elif status == 200:
            self.creator_200_seen = True
            # Clear a prior 401 only when a real dashboard/channel/video creator endpoint succeeds
            if any(
                ep in (url or "").lower()
                for ep in ("get_channel_dashboard", "get_creator_channels", "get_creator_videos")
            ):
                self.got_401 = False

    def reset_for_navigation(self) -> None:
        self.got_401 = False
        self.creator_200_seen = False

    def is_dashboard_verified(self, current_url: str, body_text: str = "") -> bool:
        url_low = (current_url or "").lower()
        if "studio.youtube.com" not in url_low:
            return False
        if any(m in url_low for m in ("accounts.google.com", "servicelogin", "signin")):
            return False
        body_low = (body_text or "").lower()
        if "oops, something went wrong" in body_low or "you must be signed in" in body_low:
            return False
        return self.creator_200_seen and not self.got_401


def disconnect_account(sessions_root: Path | str, platform_key: str) -> bool:
    """Clear saved browser session, storage state, and auth verification metadata for a platform."""
    if platform_key not in PLATFORMS:
        raise ValueError(f"Unsupported platform '{platform_key}'")
    root = Path(sessions_root)
    removed = False
    for fname in (f"{platform_key}_state.json", f"{platform_key}_auth.json", f"{platform_key}_cookies.txt"):
        fp = root / fname
        if fp.exists():
            try:
                fp.unlink()
                removed = True
            except Exception:
                pass
    profile_dir = root / platform_key
    if profile_dir.exists():
        for _ in range(3):
            shutil.rmtree(profile_dir, ignore_errors=True)
            if not profile_dir.exists():
                break
            time.sleep(0.4)
        removed = True
    return removed


def _reset_offscreen_window_placement(user_data_dir: Path | str) -> None:
    """Clear negative off-screen Chrome window coordinates saved in Default/Preferences before visible login."""
    prefs_file = Path(user_data_dir) / "Default" / "Preferences"
    if not prefs_file.exists():
        return
    try:
        data = json.loads(prefs_file.read_text(encoding="utf-8"))
        browser_cfg = data.get("browser")
        if isinstance(browser_cfg, dict) and "window_placement" in browser_cfg:
            wp = browser_cfg["window_placement"]
            if isinstance(wp, dict):
                left = int(wp.get("left", 0) or 0)
                top = int(wp.get("top", 0) or 0)
                if left < 0 or top < 0 or left > 1800 or top > 1000:
                    browser_cfg["window_placement"] = {
                        "bottom": 880,
                        "left": 100,
                        "maximized": False,
                        "right": 1320,
                        "top": 60,
                        "work_area_bottom": 1040,
                        "work_area_left": 0,
                        "work_area_right": 1920,
                        "work_area_top": 0,
                    }
                    prefs_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def launch_persistent_browser(
    playwright_instance,
    user_data_dir: Path | str,
    headless: bool = False,
    browser_channel: str = "auto",
):
    """Launch stealth persistent Chromium context; on Windows silent mode uses off-screen real Chrome to bypass HeadlessChrome blocks."""
    use_offscreen_real = bool(headless and os.name == "nt")
    effective_headless = False if use_offscreen_real else bool(headless)

    args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-infobars",
    ]
    if use_offscreen_real:
        # 100% genuine non-Headless Chrome placed completely off-screen (invisible to user, bypasses YouTube Studio/Meta/TikTok headless blocks!)
        args.extend(["--window-position=-32000,-32000", "--window-size=1366,900"])
    elif effective_headless:
        args.append("--window-size=1366,900")
    else:
        # Interactive visible window: ALWAYS force on-screen primary monitor coordinates & clear saved off-screen coords!
        _reset_offscreen_window_placement(user_data_dir)
        args.extend(["--window-position=100,60", "--window-size=1240,840"])

    kwargs: dict = {
        "user_data_dir": str(user_data_dir),
        "headless": effective_headless,
        "viewport": {"width": 1366, "height": 900} if (headless or use_offscreen_real) else None,
        "ignore_default_args": ["--enable-automation", "--no-sandbox"],
        "args": args,
    }
    if os.name == "nt":
        # Keep Chrome's native sandbox enabled on Windows so Google never flags `--no-sandbox`
        kwargs["chromium_sandbox"] = True
    if effective_headless:
        kwargs["user_agent"] = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/134.0.0.0 Safari/537.36"
        )
    channels_to_try: list[str | None]
    if browser_channel in {"chrome", "msedge"}:
        channels_to_try = [browser_channel, "msedge" if browser_channel == "chrome" else "chrome", None]
    elif browser_channel == "auto":
        channels_to_try = ["chrome", "msedge", None]
    else:
        channels_to_try = [None]

    def _clear_stale_singleton_lock() -> None:
        for fname in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
            fp = Path(user_data_dir) / fname
            if fp.exists() or fp.is_symlink():
                try:
                    fp.unlink()
                except Exception:
                    pass

    last_err: Exception | None = None
    last_system_err: Exception | None = None
    for ch in channels_to_try:
        max_tries = 2 if ch in ("chrome", "msedge") else 1
        for attempt in range(max_tries):
            try:
                call_kwargs = dict(kwargs)
                if ch:
                    call_kwargs["channel"] = ch
                return playwright_instance.chromium.launch_persistent_context(**call_kwargs)
            except Exception as exc:
                msg_low = str(exc).lower()
                is_missing_bundled = (ch is None) and ("executable doesn't exist" in msg_low or "patchright install" in msg_low)
                if not is_missing_bundled:
                    last_err = exc
                    if ch in ("chrome", "msedge"):
                        last_system_err = exc
                if any(k in msg_low for k in ("existing browser session", "profile", "singleton", "user data directory")) and attempt == 0:
                    _clear_stale_singleton_lock()
                    time.sleep(1.5)
                    continue
                if "chromium_sandbox" in kwargs and not is_missing_bundled:
                    try:
                        fallback_kwargs = dict(kwargs)
                        fallback_kwargs.pop("chromium_sandbox", None)
                        fallback_kwargs["ignore_default_args"] = ["--enable-automation"]
                        if ch:
                            fallback_kwargs["channel"] = ch
                        return playwright_instance.chromium.launch_persistent_context(**fallback_kwargs)
                    except Exception as exc2:
                        last_err = exc2
                        if ch in ("chrome", "msedge"):
                            last_system_err = exc2
                break
    final_err = last_system_err or last_err or RuntimeError("Browser launch failed")
    raise RuntimeError(
        f"Unable to launch Chrome/Edge browser context ({final_err}). "
        "Please make sure Google Chrome or Microsoft Edge is installed and not locking the profile."
    )


def _write_auth_meta(sessions_root: Path, platform_key: str, verified: bool, engine: str, cookie_count: int) -> None:
    meta_file = sessions_root / f"{platform_key}_auth.json"
    meta_file.write_text(
        json.dumps(
            {
                "platform": platform_key,
                "verified": verified,
                "engine": engine,
                "cookie_count": cookie_count,
                "verified_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def connect_account(
    sessions_root: Path | str,
    platform_key: str,
    browser_channel: str = "auto",
    wait_seconds: int = 300,
    status_cb: Callable[[str, str], None] | None = None,
    reset_profile: bool = False,
) -> Path:
    """Launch an interactive stealth browser for permanent one-time login with live verified cookie capture."""
    info = PLATFORMS[platform_key]
    root = Path(sessions_root)
    state_file = root / f"{platform_key}_state.json"

    def emit(state: str, detail: str) -> None:
        if status_cb:
            try:
                status_cb(state, detail)
            except Exception:
                pass

    # Auto-wipe stale/corrupted browser profile whenever user requests Reset OR account is currently disconnected/expired!
    already_connected = is_platform_connected(root, platform_key)
    did_reset = False
    if reset_profile or not already_connected:
        profile_dir = root / platform_key
        if profile_dir.exists() or state_file.exists() or (root / f"{platform_key}_auth.json").exists():
            emit("opening_browser", f"Clearing old {info['name']} browser session for a clean fresh login...")
            disconnect_account(root, platform_key)
            did_reset = True

    session_dir = get_session_dir(root, platform_key)
    target_url = info.get("login_url", info["url"]) if (did_reset or not already_connected) else info["url"]

    sync_pw, engine_name = get_sync_playwright()
    emit("opening_browser", f"Opening clean Chrome ({engine_name}) for {info['name']}...")

    logged_in = False
    last_cookie_count = 0

    try:
        with sync_pw() as p:
            context = launch_persistent_browser(p, session_dir, headless=False, browser_channel=browser_channel)
            closed_flag = {"closed": False}

            def _on_close(*_args):
                closed_flag["closed"] = True

            context.on("close", _on_close)
            page = context.pages[0] if context.pages else context.new_page()
            yt_tracker = YouTubeAuthTracker()

            def _on_resp(resp):
                if platform_key == "youtube":
                    yt_tracker.record_response(resp.url, resp.status)

            def _on_nav(frame):
                if platform_key == "youtube" and frame == page.main_frame:
                    if "studio.youtube.com" in (frame.url or "").lower():
                        yt_tracker.reset_for_navigation()

            page.on("response", _on_resp)
            page.on("framenavigated", _on_nav)
            try:
                page.bring_to_front()
            except Exception:
                pass
            try:
                page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass

            emit(
                "waiting_for_login",
                f"Browser opened for {info['name']}. Sign in completely and wait for your dashboard to fully load, then close Chrome.",
            )

            if wait_seconds > 0:
                deadline = time.time() + wait_seconds
                warned_401 = False
                while not closed_flag["closed"] and time.time() < deadline:
                    time.sleep(3.5)
                    if closed_flag["closed"]:
                        break
                    try:
                        if not context.pages:
                            break
                        cur_page = context.pages[0]
                        cur_cookies = context.cookies()
                        last_cookie_count = len(cur_cookies)
                        cookies_ok = has_authenticated_cookies({"cookies": cur_cookies}, platform_key)

                        # For YouTube, require REAL creator API HTTP 200 AND zero 'Oops, something went wrong' errors!
                        page_ready = True
                        if platform_key == "youtube":
                            cur_url = (cur_page.url or "").lower()
                            try:
                                body_text = cur_page.locator("body").inner_text(timeout=1200)
                            except Exception:
                                body_text = ""
                            page_ready = yt_tracker.is_dashboard_verified(cur_url, body_text)
                            if (yt_tracker.got_401 or "oops, something went wrong" in body_text.lower()) and not page_ready:
                                if not warned_401:
                                    warned_401 = True
                                    emit(
                                        "waiting_for_login",
                                        "YouTube returned an expired session error (401). Please sign in again in Chrome or close Chrome and click Reset & Re-Login.",
                                    )
                        else:
                            cur_url = (cur_page.url or "").lower()
                            if any(m.lower() in cur_url for m in info["login_url_markers"]):
                                page_ready = False

                        if cookies_ok and page_ready:
                            if not logged_in:
                                logged_in = True
                                try:
                                    context.storage_state(path=str(state_file))
                                except Exception:
                                    pass
                                _write_auth_meta(root, platform_key, True, engine_name, last_cookie_count)
                                emit(
                                    "login_detected",
                                    f"✓ {info['name']} dashboard verified! You can safely close the browser window now.",
                                )
                    except Exception:
                        if closed_flag["closed"]:
                            break
            else:
                print(f"\nOpening persistent browser for {info['name']}...")
                print("Log in manually, then return here and press ENTER.")
                input(">>> Press ENTER after completing login in browser: ")
                try:
                    state_data = context.storage_state(path=str(state_file))
                    last_cookie_count = len(state_data.get("cookies") or [])
                    if platform_key == "youtube":
                        cur_url = (page.url or "").lower()
                        body_text = page.locator("body").inner_text(timeout=1500)
                        logged_in = has_authenticated_cookies(state_data, platform_key) and yt_tracker.is_dashboard_verified(cur_url, body_text)
                    else:
                        logged_in = has_authenticated_cookies(state_data, platform_key)
                except Exception:
                    pass

            if not closed_flag["closed"]:
                if logged_in:
                    try:
                        state_data = context.storage_state(path=str(state_file))
                        last_cookie_count = len(state_data.get("cookies") or [])
                    except Exception:
                        pass
                try:
                    context.close()
                except Exception:
                    pass
    except Exception as exc:
        emit("error", f"Browser launch failed: {exc}")
        raise

    if logged_in:
        _write_auth_meta(root, platform_key, True, engine_name, last_cookie_count)
        emit("connected", f"✓ {info['name']} permanently connected and verified on this PC.")
    else:
        # Never leave half-baked / unverified state behind as "connected"
        _write_auth_meta(root, platform_key, False, engine_name, last_cookie_count)
        if state_file.exists():
            try:
                state_file.unlink()
            except Exception:
                pass
        emit(
            "incomplete",
            f"Browser closed before {info['name']} dashboard verified. Click Connect Account to sign in freshly.",
        )
    return session_dir


def verify_platform_session(
    sessions_root: Path | str,
    platform_key: str,
    browser_channel: str = "auto",
) -> tuple[bool, str]:
    """Live-test a saved platform session headlessly to confirm cookies and API auth are genuinely active."""
    if platform_key not in PLATFORMS:
        return False, f"Unsupported platform: {platform_key}"
    info = PLATFORMS[platform_key]
    root = Path(sessions_root)
    if not is_platform_connected(root, platform_key):
        return False, f"{info['name']} is not connected yet. Click Connect Account first."

    session_dir = get_session_dir(root, platform_key)
    state_file = root / f"{platform_key}_state.json"
    sync_pw, engine_name = get_sync_playwright()

    try:
        with sync_pw() as p:
            ctx = launch_persistent_browser(p, session_dir, headless=True, browser_channel=browser_channel)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                yt_tracker = YouTubeAuthTracker()

                def _chk_resp(resp):
                    if platform_key == "youtube":
                        yt_tracker.record_response(resp.url, resp.status)

                page.on("response", _chk_resp)
                page.goto(info["verify_url"], wait_until="domcontentloaded", timeout=40000)
                time.sleep(7 if platform_key == "youtube" else 3)
                final_url = page.url.lower()
                try:
                    body_text = page.locator("body").inner_text(timeout=2000)
                except Exception:
                    body_text = ""
                state_data = ctx.storage_state(path=str(state_file))
                has_auth = has_authenticated_cookies(state_data, platform_key)
                hit_login = any(m.lower() in final_url for m in info["login_url_markers"])

                if platform_key == "youtube":
                    yt_ok = yt_tracker.is_dashboard_verified(final_url, body_text)
                    session_valid = has_auth and not hit_login and yt_ok
                else:
                    session_valid = has_auth and not hit_login

                if session_valid:
                    _write_auth_meta(root, platform_key, True, engine_name, len(state_data.get("cookies") or []))
                    return True, f"✓ {info['name']} session is live and active ({engine_name})."

                _write_auth_meta(root, platform_key, False, engine_name, len(state_data.get("cookies") or []))
                if state_file.exists():
                    try:
                        state_file.unlink()
                    except Exception:
                        pass
                if platform_key == "youtube":
                    if yt_tracker.got_401 or "oops, something went wrong" in body_text.lower():
                        reason_hint = "Google returned HTTP 401 ('Oops, something went wrong' — sign-in expired)"
                    elif hit_login:
                        reason_hint = "redirected to Google Sign-In"
                    else:
                        reason_hint = "YouTube Studio dashboard API did not verify"
                else:
                    reason_hint = "redirected to login"
                return False, f"{info['name']} session expired ({reason_hint}). Click Connect Account (auto-resets browser profile) and sign in freshly."
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass
    except Exception as exc:
        return False, f"Verification check error: {exc}"
