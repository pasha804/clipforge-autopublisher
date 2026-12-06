import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

from clipforge.studio.server import create_app
from clipforge.studio.storage import StudioStorage


class TestStudioAPI(unittest.TestCase):
    def test_templates_settings_accounts_and_upload_status_badge(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(data_root=tmp)
            client = TestClient(app)

            # 1. Health & 7 Templates with Previews
            r_health = client.get("/api/health")
            self.assertEqual(r_health.status_code, 200)

            r_tmpl = client.get("/api/templates")
            self.assertEqual(r_tmpl.status_code, 200)
            templates = r_tmpl.json()["templates"]
            self.assertEqual(len(templates), 7)
            for t in templates:
                r_img = client.get(t["preview_url"])
                self.assertEqual(r_img.status_code, 200)

            # 2. Settings Save & Read
            r_set = client.post(
                "/api/settings",
                json={
                    "gemini_api_key": "AIzaTestKey123",
                    "storage_dir": str(Path(tmp) / "my_clips"),
                    "auto_upload_first_clip": True,
                    "auto_upload_platforms": ["youtube", "tiktok"],
                    "browser_channel": "msedge",
                },
            )
            self.assertEqual(r_set.status_code, 200)
            self.assertEqual(r_set.json()["gemini_api_key"], "AIzaTestKey123")

            # 3. Accounts endpoint
            r_acc = client.get("/api/accounts")
            self.assertEqual(r_acc.status_code, 200)
            self.assertEqual(len(r_acc.json()["accounts"]), 3)

            # 4. Clip Library & Uploaded Banner Verification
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
