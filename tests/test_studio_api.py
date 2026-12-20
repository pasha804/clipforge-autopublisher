import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

from clipforge.studio.licensing import generate_license_key, get_machine_fingerprint
from clipforge.studio.server import create_app
from clipforge.studio.storage import StudioStorage


class TestStudioAPI(unittest.TestCase):
    def test_templates_settings_accounts_and_upload_status_badge(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(data_root=tmp)
            client = TestClient(app)

            # 1. Health & 16 Templates with Previews
            r_health = client.get("/api/health")
            self.assertEqual(r_health.status_code, 200)

            r_tmpl = client.get("/api/templates")
            self.assertEqual(r_tmpl.status_code, 200)
            templates = r_tmpl.json()["templates"]
            self.assertEqual(len(templates), 16)
            for t in templates:
                r_img = client.get(t["preview_url"])
                self.assertEqual(r_img.status_code, 200)

            # 2. License Status & Activation
            r_lic0 = client.get("/api/license/status")
            self.assertEqual(r_lic0.status_code, 200)
            self.assertFalse(r_lic0.json()["activated"])
            machine_id = r_lic0.json()["machine_id"]
            self.assertEqual(machine_id, get_machine_fingerprint())

            bad_act = client.post("/api/license/activate", json={"license_key": "INVALID-KEY-0000"})
            self.assertEqual(bad_act.status_code, 400)

            good_key = generate_license_key(customer_name="PashaBuyer", machine_id=machine_id, tier="PRO")
            good_act = client.post("/api/license/activate", json={"license_key": good_key})
            self.assertEqual(good_act.status_code, 200)
            self.assertTrue(good_act.json()["activated"])

            # 3. Settings & Multi-AI Test
            r_set = client.post(
                "/api/settings",
                json={
                    "ai_provider": "groq",
                    "gemini_api_key": "AIzaTestKey123",
                    "groq_api_key": "gsk_test_123",
                    "openrouter_api_key": "sk-or-test-123",
                    "storage_dir": str(Path(tmp) / "my_clips"),
                    "auto_upload_first_clip": True,
                    "auto_upload_platforms": ["youtube", "tiktok"],
                    "daily_slots": ["17:00", "19:00"],
                    "browser_channel": "msedge",
                },
            )
            self.assertEqual(r_set.status_code, 200)
            self.assertEqual(r_set.json()["ai_provider"], "groq")
            self.assertEqual(r_set.json()["groq_api_key"], "gsk_test_123")

            with patch("clipforge.studio.server.verify_ai_api_key", return_value=(True, "Connected to Groq")):
                r_ai = client.post("/api/settings/test-ai", json={"provider": "groq", "api_key": "gsk_test_123"})
                self.assertEqual(r_ai.status_code, 200)
                self.assertTrue(r_ai.json()["ok"])

            # 4. Accounts endpoint (4 platforms: TikTok, Instagram, YouTube, Facebook)
            r_acc = client.get("/api/accounts")
            self.assertEqual(r_acc.status_code, 200)
            ids = [a["id"] for a in r_acc.json()["accounts"]]
            self.assertEqual(set(ids), {"tiktok", "instagram", "youtube", "facebook"})

            # 5. Scheduled Post Queue CRUD (Basic Auto-Poster)
            sample_media = Path(tmp) / "daily_reel.mp4"
            sample_media.write_bytes(b"video-bytes")
            r_sched = client.post(
                "/api/schedule",
                json={
                    "media_path": str(sample_media),
                    "caption": "Roz sham 7 baje auto post! #viral #fyp",
                    "platforms": ["facebook", "tiktok", "instagram"],
                    "schedule_mode": "daily_slot",
                },
            )
            self.assertEqual(r_sched.status_code, 200)
            post_id = r_sched.json()["post"]["id"]
            self.assertEqual(r_sched.json()["post"]["status"], "pending")

            r_list = client.get("/api/schedule")
            self.assertEqual(r_list.status_code, 200)
            self.assertEqual(len(r_list.json()["posts"]), 1)

            r_del = client.delete(f"/api/schedule/{post_id}")
            self.assertEqual(r_del.status_code, 200)
            self.assertEqual(len(client.get("/api/schedule").json()["posts"]), 0)

            # 6. Clip Library & Uploaded Banner Verification
            storage = StudioStorage(data_root=tmp)
            storage.upsert_clip(
                {
                    "id": "job_demo_c01",
                    "title": "Test Viral Clip",
                    "hook": "Wait for the twist!",
                    "template_id": "cyber_gamer",
                    "template_name": "Cyber Gamer HUD",
                    "video_path": str(Path(tmp) / "v.mp4"),
                    "thumbnail_path": str(Path(tmp) / "v.jpg"),
                    "uploaded": False,
                    "upload_banner": "Ready on local disk",
                    "uploads": {},
                }
            )
            storage.record_upload_result("job_demo_c01", "youtube", True)

            r_clips = client.get("/api/clips")
            self.assertEqual(r_clips.status_code, 200)
            clips = r_clips.json()["clips"]
            self.assertEqual(len(clips), 1)
            self.assertTrue(clips[0]["uploaded"])
            self.assertEqual(clips[0]["upload_banner"], "This clip has been uploaded")
            self.assertEqual(clips[0]["uploads"]["youtube"]["status"], "uploaded")


if __name__ == "__main__":
    unittest.main()
