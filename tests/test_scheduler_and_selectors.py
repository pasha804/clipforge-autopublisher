from datetime import datetime, timedelta
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clipforge.publisher.selectors import get_selectors, load_selectors_config
from clipforge.studio.scheduler_worker import SchedulerWorker, assign_next_daily_slot
from clipforge.studio.storage import StudioStorage


class TestSchedulerAndSelectors(unittest.TestCase):
    def test_default_selectors_include_all_four_platforms(self):
        cfg = load_selectors_config()
        for plat in ("youtube", "tiktok", "instagram", "facebook"):
            self.assertIn(plat, cfg)
            self.assertTrue(get_selectors(plat))

    def test_assign_next_daily_slot_avoids_duplicate_booking(self):
        now = datetime(2026, 12, 7, 14, 0, 0)
        slot1 = assign_next_daily_slot(["17:00", "19:00"], existing_posts=[], now=now)
        self.assertEqual(slot1, "2026-12-07T17:00")

        existing = [{"scheduled_at": "2026-12-07T17:00", "status": "pending"}]
        slot2 = assign_next_daily_slot(["17:00", "19:00"], existing_posts=existing, now=now)
        self.assertEqual(slot2, "2026-12-07T19:00")

        existing.append({"scheduled_at": "2026-12-07T19:00", "status": "pending"})
        slot3 = assign_next_daily_slot(["17:00", "19:00"], existing_posts=existing, now=now)
        self.assertEqual(slot3, "2026-12-08T17:00")

    def test_scheduler_worker_processes_due_post(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = StudioStorage(data_root=tmp)
            media = Path(tmp) / "daily_post.mp4"
            media.write_bytes(b"fake_video_bytes")
            # Create genuine platform auth cookie fixtures so all 3 platforms count as connected
            sess_root = Path(storage.load_settings()["sessions_dir"])
            cookie_map = {"facebook": "c_user", "tiktok": "sessionid", "instagram": "sessionid"}
            for plat, ck_name in cookie_map.items():
                (sess_root / f"{plat}_state.json").write_text(
                    f'{{"cookies":[{{"name":"{ck_name}","value":"auth_token_1"}}]}}',
                    encoding="utf-8",
                )

            due_time = (datetime.now() - timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M")
            post = storage.upsert_scheduled_post(
                {
                    "id": "sched_test_01",
                    "media_path": str(media),
                    "media_type": "video",
                    "caption": "Daily motivation reel! #fyp",
                    "platforms": ["facebook", "tiktok", "instagram"],
                    "scheduled_at": due_time,
                    "status": "pending",
                    "results": {},
                }
            )
            self.assertEqual(post["status"], "pending")

            worker = SchedulerWorker(storage=storage)
            with patch("clipforge.studio.scheduler_worker.publish_facebook_post", return_value=True), \
                 patch("clipforge.studio.scheduler_worker.publish_tiktok", return_value=True), \
                 patch("clipforge.studio.scheduler_worker.publish_instagram_reel", return_value=True):
                processed = worker.process_due_posts()

            self.assertEqual(processed, ["sched_test_01"])
            updated = storage.get_scheduled_post("sched_test_01")
            self.assertEqual(updated["status"], "posted")
            self.assertEqual(updated["results"]["facebook"]["status"], "posted")
            self.assertEqual(updated["results"]["tiktok"]["status"], "posted")
            self.assertEqual(updated["results"]["instagram"]["status"], "posted")


if __name__ == "__main__":
    unittest.main()
