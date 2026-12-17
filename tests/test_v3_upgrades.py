from datetime import date
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

from clipforge.editor.smart_editor import (
    build_keep_segments,
    remap_cues_to_keep_segments,
    trim_dead_air_and_remap_cues,
)
from clipforge.publisher.session_manager import has_authenticated_cookies, is_platform_connected
from clipforge.studio.licensing import generate_license_key, verify_license_key
from clipforge.studio.server import create_app


class TestClipForgeV3Upgrades(unittest.TestCase):
    def test_cf3_expiry_licensing_valid_expired_and_lifetime(self):
        secret = "TEST-PRIV-SECRET-998877"
        mid = "AABBCC112233"

        life_key = generate_license_key("PashaVIP", machine_id=mid, tier="LIFETIME", secret=secret, version=3)
        self.assertTrue(life_key.startswith("CF3-LIFETIME-"))
        ok, info = verify_license_key(life_key, machine_id=mid, secret=secret)
        self.assertTrue(ok)
        self.assertEqual(info["expires_at"], "LIFETIME")

        dated_key = generate_license_key(
            "MonthlyBuyer", machine_id=mid, tier="PRO", secret=secret, expiry_date="20261231", version=3
        )
        ok_before, info_before = verify_license_key(dated_key, machine_id=mid, secret=secret, today=date(2026, 12, 17))
        self.assertTrue(ok_before)
        self.assertEqual(info_before["expires_at"], "2026-12-31")

        ok_after, info_after = verify_license_key(dated_key, machine_id=mid, secret=secret, today=date(2027, 1, 2))
        self.assertFalse(ok_after)
        self.assertTrue(info_after.get("expired"))

        # Legacy CF2 remains 100% compatible
        v2_key = generate_license_key("LegacyUser", machine_id=mid, tier="PRO", secret=secret, version=2)
        self.assertTrue(v2_key.startswith("CF2-PRO-"))
        ok_v2, _ = verify_license_key(v2_key, machine_id=mid, secret=secret)
        self.assertTrue(ok_v2)

    def test_seller_keygen_studio_api_issue_verify_revoke_and_csv(self):
        tools_dir = str(Path(__file__).resolve().parents[1] / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        from keygen_studio import create_keygen_app

        with tempfile.TemporaryDirectory() as tmp:
            app = create_keygen_app(data_dir=tmp)
            client = TestClient(app)

            r_info = client.get("/api/info")
            self.assertEqual(r_info.status_code, 200)
            self.assertTrue((Path(tmp) / "secret.key").exists())

            r_issue = client.post(
                "/api/keys/issue",
                json={
                    "customer_name": "AliKhan",
                    "machine_id": "112233AABBCC",
                    "tier": "PRO",
                    "days_valid": 30,
                    "price": 5000,
                    "currency": "PKR",
                    "contact": "+923001112223",
                },
            )
            self.assertEqual(r_issue.status_code, 200)
            key = r_issue.json()["entry"]["license_key"]
            self.assertTrue(key.startswith("CF3-PRO-ALIKHAN-112233AABBCC-"))

            r_ver = client.post("/api/keys/verify", json={"license_key": key, "machine_id": "112233AABBCC"})
            self.assertTrue(r_ver.json()["ok"])

            r_ledger = client.get("/api/ledger").json()
            self.assertEqual(r_ledger["stats"]["active"], 1)
            self.assertEqual(r_ledger["stats"]["pkr"], 5000.0)

            client.post("/api/ledger/toggle-revoke", json={"license_key": key})
            r_ver_rev = client.post("/api/keys/verify", json={"license_key": key, "machine_id": "112233AABBCC"})
            self.assertFalse(r_ver_rev.json()["ok"])

            r_csv = client.get("/api/ledger/export.csv")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("AliKhan", r_csv.text)

    def test_session_manager_eliminates_false_positive_empty_chrome_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess_root = Path(tmp)
            # Simulate Chromium opening & creating Default/Preferences without user signing in
            (sess_root / "youtube" / "Default").mkdir(parents=True)
            (sess_root / "youtube" / "Default" / "Preferences").write_text("{}", encoding="utf-8")
            (sess_root / "youtube_state.json").write_text(
                json.dumps({"cookies": [{"name": "VISITOR_INFO1_LIVE", "value": "guest"}]}), encoding="utf-8"
            )
            self.assertFalse(is_platform_connected(sess_root, "youtube"))

            # Now write a genuine authenticated YouTube cookie
            state = {"cookies": [{"name": "SAPISID", "value": "real_auth_token_123"}]}
            self.assertTrue(has_authenticated_cookies(state, "youtube"))
            (sess_root / "youtube_state.json").write_text(json.dumps(state), encoding="utf-8")
            self.assertTrue(is_platform_connected(sess_root, "youtube"))

    def test_account_connect_status_and_verify_api_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(data_root=tmp, start_scheduler=False)
            client = TestClient(app)

            r_st = client.get("/api/accounts/connect-status/youtube")
            self.assertEqual(r_st.status_code, 200)
            self.assertEqual(r_st.json()["state"], "idle")
            self.assertFalse(r_st.json()["connected"])

            r_ver = client.post("/api/accounts/verify/youtube")
            self.assertEqual(r_ver.status_code, 200)
            self.assertFalse(r_ver.json()["ok"])

    def test_smart_editor_silence_keep_segments_and_caption_remap(self):
        keep = build_keep_segments(duration=20.0, silences=[(5.0, 8.0), (14.0, 16.0)], pad=0.15)
        self.assertEqual(len(keep), 3)
        cues = [
            {"rel_start": 1.0, "rel_end": 4.0, "text": "Intro"},
            {"rel_start": 9.0, "rel_end": 12.0, "text": "Middle"},
        ]
        remapped = remap_cues_to_keep_segments(cues, keep)
        self.assertEqual(len(remapped), 2)
        self.assertAlmostEqual(remapped[0]["rel_start"], 1.0, places=2)
        # 3s silence minus 0.30s breath padding = 2.70s compressed before t=9.0
        self.assertAlmostEqual(remapped[1]["rel_start"], 6.3, places=2)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    def test_smart_editor_real_ffmpeg_silence_trim(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "with_silence.mp4"
            out = tmp_path / "trimmed.mp4"
            # Build 5.5s clip: 1.5s tone + 2.5s pure silence + 1.5s tone
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-f", "lavfi", "-i", "testsrc=duration=5.5:size=640x360:rate=15",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2.5",
                    "-f", "lavfi", "-i", "sine=frequency=520:duration=1.5",
                    "-filter_complex", "[1:a][2:a][3:a]concat=n=3:v=0:a=1[a]",
                    "-map", "0:v", "-map", "[a]",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src),
                ],
                capture_output=True,
                check=True,
            )
            cues = [
                {"rel_start": 0.2, "rel_end": 1.3, "text": "Part one"},
                {"rel_start": 4.2, "rel_end": 5.3, "text": "Part two"},
            ]
            final_path, remapped, saved = trim_dead_air_and_remap_cues(src, out, cues, duration=5.5)
            self.assertEqual(final_path, out)
            self.assertTrue(out.exists())
            self.assertGreater(saved, 1.5)
            self.assertLess(remapped[1]["rel_start"], 3.0)


if __name__ == "__main__":
    unittest.main()
