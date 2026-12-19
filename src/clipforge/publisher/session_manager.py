"""Stealth persistent browser session manager (Patchright-first) for YouTube, TikTok, Instagram, and Facebook."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import time
from typing import Callable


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


def disconnect_account(sessions_root: Path | str, platform_key: str) -> bool:
    """Clear saved browser session, storage state, and auth verification metadata for a platform."""
    if platform_key not in PLATFORMS:
        raise ValueError(f"Unsupported platform '{platform_key}'")
    root = Path(sessions_root)
    removed = False
    for fname in (f"{platform_key}_state.json", f"{platform_key}_auth.json"):
        fp = root / fname
        if fp.exists():
            fp.unlink()
            removed = True
    profile_dir = root / platform_key
    if profile_dir.exists():
        shutil.rmtree(profile_dir, ignore_errors=True)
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
        "ignore_default_args": ["--enable-automation"],
        "args": args,
    }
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

    last_err: Exception | None = None
    for ch in channels_to_try:
        try:
            call_kwargs = dict(kwargs)
            if ch:
                call_kwargs["channel"] = ch
            return playwright_instance.chromium.launch_persistent_context(**call_kwargs)
        except Exception as exc:
            last_err = exc
            continue
    raise RuntimeError(
        f"Unable to launch Chrome/Edge browser context ({last_err}). "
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
) -> Path:
    """Launch an interactive stealth browser for permanent one-time login with live cookie capture."""
    info = PLATFORMS[platform_key]
    root = Path(sessions_root)
    session_dir = get_session_dir(root, platform_key)
    state_file = root / f"{platform_key}_state.json"

    def emit(state: str, detail: str) -> None:
        if status_cb:
            try:
                status_cb(state, detail)
            except Exception:
                pass

    sync_pw, engine_name = get_sync_playwright()
    emit("opening_browser", f"Opening stealth browser ({engine_name}) for {info['name']}...")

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
            yt_auth_401 = {"hit": False}

            def _on_resp(resp):
                if platform_key == "youtube" and "studio.youtube.com/youtubei/v1/" in resp.url:
                    if resp.status == 401:
                        yt_auth_401["hit"] = True
                    elif resp.status == 200:
                        yt_auth_401["hit"] = False

            page.on("response", _on_resp)
            try:
                page.bring_to_front()
            except Exception:
                pass
            try:
                page.goto(info["url"], wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass

            emit(
                "waiting_for_login",
                f"Browser opened for {info['name']}. Sign in completely and wait for your dashboard to load, then close the browser window.",
            )

            if wait_seconds > 0:
                deadline = time.time() + wait_seconds
                while not closed_flag["closed"] and time.time() < deadline:
                    time.sleep(4.0)
                    if closed_flag["closed"]:
                        break
                    try:
                        if not context.pages:
                            break
                        cur_cookies = context.cookies()
                        last_cookie_count = len(cur_cookies)
                        cookies_ok = has_authenticated_cookies({"cookies": cur_cookies}, platform_key)

                        # For YouTube, wait until Studio dashboard actually loaded (NOT mid-Google OAuth!)
                        page_ready = True
                        if platform_key == "youtube":
                            cur_url = (context.pages[0].url or "").lower()
                            page_ready = ("studio.youtube.com/channel/" in cur_url) and (not yt_auth_401["hit"])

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
                    logged_in = has_authenticated_cookies(state_data, platform_key)
                except Exception:
                    pass

            if not closed_flag["closed"]:
                try:
                    state_data = context.storage_state(path=str(state_file))
                    last_cookie_count = len(state_data.get("cookies") or [])
                    if has_authenticated_cookies(state_data, platform_key):
                        logged_in = True
                except Exception:
                    pass
                try:
                    context.close()
                except Exception:
                    pass
    except Exception as exc:
        emit("error", f"Browser launch failed: {exc}")
        raise

    if logged_in or is_platform_connected(root, platform_key):
        _write_auth_meta(root, platform_key, True, engine_name, last_cookie_count)
        emit("connected", f"✓ {info['name']} permanently connected and verified on this PC.")
    else:
        emit(
            "incomplete",
            f"Browser closed before {info['name']} login completed. Click Connect Account and finish signing in.",
        )
    return session_dir


def verify_platform_session(
    sessions_root: Path | str,
    platform_key: str,
    browser_channel: str = "auto",
) -> tuple[bool, str]:
    """Live-test a saved platform session headlessly to confirm cookies are still active."""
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
                got_401 = {"hit": False}

                def _chk_resp(resp):
                    if platform_key == "youtube" and "studio.youtube.com/youtubei/v1/" in resp.url and resp.status == 401:
                        got_401["hit"] = True

                page.on("response", _chk_resp)
                page.goto(info["verify_url"], wait_until="domcontentloaded", timeout=40000)
                time.sleep(6 if platform_key == "youtube" else 3)
                final_url = page.url.lower()
                state_data = ctx.storage_state(path=str(state_file))
                has_auth = has_authenticated_cookies(state_data, platform_key)
                hit_login = any(m.lower() in final_url for m in info["login_url_markers"])
                if has_auth and not hit_login and not got_401["hit"]:
                    _write_auth_meta(root, platform_key, True, engine_name, len(state_data.get("cookies") or []))
                    return True, f"✓ {info['name']} session is live and active ({engine_name})."
                _write_auth_meta(root, platform_key, False, engine_name, len(state_data.get("cookies") or []))
                if state_file.exists():
                    try:
                        state_file.unlink()
                    except Exception:
                        pass
                reason_hint = "Google returned HTTP 401 (sign-in expired)" if got_401["hit"] else "redirected to login"
                return False, f"{info['name']} session expired ({reason_hint}). Please click Re-Login and wait for your dashboard to load."
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass
    except Exception as exc:
        return False, f"Verification check error: {exc}"
