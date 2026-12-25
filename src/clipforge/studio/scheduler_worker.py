"""Background daily/custom post queue worker for Facebook, TikTok, Instagram, and YouTube."""

from datetime import datetime, timedelta
from pathlib import Path
import threading
import time

from clipforge.discovery.roman_urdu import ensure_roman_urdu_text
from clipforge.publisher.facebook_reels import publish_facebook_post
from clipforge.publisher.instagram_reels import publish_instagram_reel
from clipforge.publisher.session_manager import get_session_dir, is_platform_connected, platform_browser_lock
from clipforge.publisher.tiktok import publish_tiktok
from clipforge.publisher.youtube_shorts import publish_youtube_short
from clipforge.studio.storage import StudioStorage


def slots_for_posts_per_day(posts_per_day: int = 2, custom_slots: list[str] | None = None) -> list[str]:
    """Return balanced daily posting time slots matching 1/day, 2/day, or 3/day drip preference."""
    n = int(posts_per_day or 0)
    if n == 1:
        return [custom_slots[0]] if (custom_slots and len(custom_slots) >= 1) else ["18:00"]
    if n == 2:
        if custom_slots and len(custom_slots) >= 2:
            return custom_slots[:2]
        return ["13:00", "19:00"]
    if n >= 3:
        if custom_slots and len(custom_slots) >= 3:
            return custom_slots[:3]
        return ["11:00", "16:00", "20:30"]
    return custom_slots or ["17:00", "19:00"]


def assign_next_daily_slot(
    daily_slots: list[str],
    existing_posts: list[dict],
    now: datetime | None = None,
) -> str:
    """Pick the earliest upcoming daily HH:MM slot not already booked by a pending/posted queue item."""
    ref = now or datetime.now()
    normalized_slots = []
    for raw in (daily_slots or ["17:00", "19:00"]):
        parts = str(raw).strip().split(":")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            h, m = int(parts[0]), int(parts[1])
            if 0 <= h <= 23 and 0 <= m <= 59:
                normalized_slots.append((h, m))
    if not normalized_slots:
        normalized_slots = [(17, 0), (19, 0)]
    normalized_slots = sorted(set(normalized_slots))

    taken = {
        str(p.get("scheduled_at", ""))[:16]
        for p in existing_posts
        if p.get("status") in ("pending", "running", "posted")
    }

    for day_offset in range(0, 60):
        day = ref.date() + timedelta(days=day_offset)
        for h, m in normalized_slots:
            candidate_dt = datetime(day.year, day.month, day.day, h, m)
            if candidate_dt <= ref:
                continue
            slot_str = candidate_dt.strftime("%Y-%m-%dT%H:%M")
            if slot_str not in taken:
                return slot_str
    return (ref + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")


def _parse_schedule_dt(value: str) -> datetime | None:
    raw = (value or "").strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(raw[:19], fmt)
        except ValueError:
            continue
    return None


class SchedulerWorker:
    """Polls scheduled social queue and auto-publishes due media+caption posts."""

    def __init__(self, storage: StudioStorage, poll_interval: float = 25.0):
        self.storage = storage
        self.poll_interval = poll_interval
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._run_lock = threading.Lock()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()

    def _loop(self) -> None:
        while not self._stop_evt.is_set():
            try:
                self.process_due_posts()
            except Exception:
                pass
            self._stop_evt.wait(self.poll_interval)

    def publish_post_item(self, post: dict, only_failed: bool = False) -> dict:
        settings = self.storage.load_settings()
        sess_root = Path(settings["sessions_dir"])
        browser_ch = settings.get("browser_channel", "auto")
        remote_sel = settings.get("remote_selectors_url", "")
        run_headless = bool(settings.get("silent_background_uploads", True))
        media_path = Path(post["media_path"])
        caption = ensure_roman_urdu_text(str(post.get("caption", "")))

        post["status"] = "running"
        self.storage.upsert_scheduled_post(post)

        existing_results: dict = dict(post.get("results") or {}) if only_failed else {}
        clip_id = str(post.get("clip_id") or "").strip()
        linked_clip = self.storage.get_clip(clip_id) if clip_id else None
        linked_uploads = (linked_clip or {}).get("uploads") or {}

        results: dict = dict(existing_results)
        any_ok = any(r.get("status") == "posted" for r in results.values())
        for plat in post.get("platforms", []):
            # In retry-failed mode, NEVER re-upload a platform that already posted (in Queue OR Library)!
            if only_failed and (
                results.get(plat, {}).get("status") == "posted"
                or linked_uploads.get(plat, {}).get("status") == "uploaded"
            ):
                results[plat] = {
                    "status": "posted",
                    "detail": "Already uploaded",
                    "timestamp": results.get(plat, {}).get("timestamp") or datetime.now().strftime("%Y-%m-%d %H:%M"),
                }
                any_ok = True
                continue
            if not is_platform_connected(sess_root, plat):
                err_msg = f"Account not connected ({plat})"
                results[plat] = {"status": "failed", "detail": err_msg}
                if clip_id:
                    self.storage.record_upload_result(clip_id, plat, False, err_msg)
                continue
            sess = get_session_dir(sess_root, plat)
            shot = media_path.with_name(f"{media_path.stem}_{plat}_sched_proof.png")
            try:
                ok = False
                with platform_browser_lock(plat, timeout=120.0):
                    if plat == "facebook":
                        ok = publish_facebook_post(
                            media_path,
                            caption,
                            sess,
                            screenshot_path=shot,
                            headless=run_headless,
                            browser_channel=browser_ch,
                            remote_selectors_url=remote_sel,
                        )
                    elif plat == "tiktok":
                        ok = publish_tiktok(
                            media_path,
                            caption,
                            sess,
                            screenshot_path=shot,
                            headless=run_headless,
                            browser_channel=browser_ch,
                        )
                    elif plat == "instagram":
                        ok = publish_instagram_reel(
                            media_path,
                            caption,
                            sess,
                            screenshot_path=shot,
                            headless=run_headless,
                            browser_channel=browser_ch,
                        )
                    elif plat == "youtube":
                        yt_title = ensure_roman_urdu_text(post.get("youtube_title") or (caption.splitlines()[0] if caption.strip() else "Daily Short #Shorts"))[:95]
                        yt_desc = ensure_roman_urdu_text(post.get("youtube_description") or caption)
                        ok = publish_youtube_short(
                            media_path,
                            yt_title,
                            yt_desc,
                            sess,
                            screenshot_path=shot,
                            headless=run_headless,
                            browser_channel=browser_ch,
                        )
                any_ok = any_ok or bool(ok)
                detail_msg = "Posted automatically" if ok else "Upload incomplete"
                results[plat] = {
                    "status": "posted" if ok else "failed",
                    "detail": detail_msg,
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
                }
                if clip_id:
                    self.storage.record_upload_result(clip_id, plat, bool(ok), detail_msg)
            except Exception as exc:
                err_txt = str(exc)
                results[plat] = {"status": "failed", "detail": err_txt}
                if clip_id:
                    self.storage.record_upload_result(clip_id, plat, False, err_txt[:260])

        failed_plats = [f"{p}: {r.get('detail', 'failed')}" for p, r in results.items() if r.get("status") != "posted"]
        post["results"] = results
        post["status"] = "posted" if (any_ok and not failed_plats) else ("partial" if any_ok else "failed")
        post["last_error"] = " | ".join(failed_plats) if failed_plats else ""
        post["last_run_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        saved = self.storage.upsert_scheduled_post(post)
        if any_ok and settings.get("webhook_url"):
            from clipforge.studio.webhooks import emit_webhook_event

            emit_webhook_event(settings["webhook_url"], "scheduled_posted", {"post_id": saved["id"], "results": results})
        return saved

    def process_due_posts(self, now: datetime | None = None) -> list[str]:
        if not self._run_lock.acquire(blocking=False):
            return []
        processed: list[str] = []
        try:
            ref = now or datetime.now()
            for post in self.storage.list_scheduled_posts():
                if post.get("status") != "pending":
                    continue
                due_dt = _parse_schedule_dt(post.get("scheduled_at", ""))
                if not due_dt or due_dt > ref:
                    continue
                if not Path(post.get("media_path", "")).exists():
                    post["status"] = "failed"
                    post["results"] = {"error": {"status": "failed", "detail": "Media file missing on disk"}}
                    self.storage.upsert_scheduled_post(post)
                    processed.append(post["id"])
                    continue
                self.publish_post_item(post)
                processed.append(post["id"])
        finally:
            self._run_lock.release()
        return processed
