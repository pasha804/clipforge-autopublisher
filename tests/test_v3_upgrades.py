from datetime import date
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

from clipforge.ai.gemini_analyzer import analyze_transcript_for_clips
from clipforge.ai.key_pool import build_ordered_key_pool, clear_key_cooldown, get_key_cooldown_remaining, mark_key_exhausted
from clipforge.discovery.transcriber import chunk_cues_for_reels, write_ass_file
from clipforge.editor.renderer import _build_base_layout_parts
from clipforge.editor.smart_editor import (
    build_keep_segments,
    remap_cues_to_keep_segments,
    trim_dead_air_and_remap_cues,
)
from clipforge.publisher.seo_pack import generate_seo_pack
from clipforge.publisher.session_manager import (
    _reset_offscreen_window_placement,
    has_authenticated_cookies,
    is_platform_connected,
)
from clipforge.studio.licensing import generate_license_key, get_machine_fingerprint, verify_license_key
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

            # Verify off-screen Chrome window coordinates (-32000) are reset back onto primary monitor before login
            prefs = sess_root / "youtube" / "Default" / "Preferences"
            prefs.write_text(
                json.dumps({"browser": {"window_placement": {"left": -32000, "top": -32000, "right": -30634, "bottom": -31100}}}),
                encoding="utf-8",
            )
            _reset_offscreen_window_placement(sess_root / "youtube")
            fixed = json.loads(prefs.read_text(encoding="utf-8"))["browser"]["window_placement"]
            self.assertEqual(fixed["left"], 100)
            self.assertEqual(fixed["top"], 60)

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

    def test_multi_key_failover_pool_rotates_on_429_to_backup_key(self):
        from unittest.mock import MagicMock, patch

        settings = {
            "ai_provider": "openrouter",
            "ai_keys": [
                {"provider": "openrouter", "api_key": "sk-or-exhausted-1", "label": "OR #1"},
                {"provider": "openrouter", "api_key": "sk-or-backup-2", "label": "OR #2"},
            ],
        }
        pool = build_ordered_key_pool(settings)
        self.assertEqual(len(pool), 2)
        clear_key_cooldown("sk-or-exhausted-1")
        clear_key_cooldown("sk-or-backup-2")

        r429 = MagicMock(status_code=429, text="rate limit")
        r200 = MagicMock(status_code=200)
        r200.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "clips": [
                                    {
                                        "start_sec": 10,
                                        "end_sec": 52,
                                        "viral_score": 95,
                                        "hook": "Insane clutch moment!",
                                        "header_main": "UNREAL CLUTCH",
                                        "reason": "High retention action",
                                        "youtube_title": "Insane Clutch! #Shorts",
                                        "youtube_description": "short",
                                        "tiktok_caption": "short",
                                        "instagram_caption": "short",
                                    }
                                ]
                            }
                        )
                    }
                }
            ]
        }

        cues = [{"start_sec": 0.0, "end_sec": 55.0, "text": "Insane clutch moment happening right now!"}]
        with patch("clipforge.ai.gemini_analyzer.discover_openrouter_free_models", return_value=["openrouter/free"]), \
             patch("clipforge.ai.gemini_analyzer.httpx.post", side_effect=[r429, r200]):
            res = analyze_transcript_for_clips(
                cues=cues,
                video_title="GTA 6 Stream",
                streamer="Pasha",
                game="GTA 6",
                clip_count=1,
                total_duration=120.0,
                category="gaming",
                key_pool=pool,
            )

        self.assertIn("OR #2", res["engine"])
        self.assertGreater(get_key_cooldown_remaining("sk-or-exhausted-1"), 0)
        # Auto-enriched rich SEO description (> 350 chars even when LLM returned 'short')
        self.assertGreater(len(res["clips"][0]["youtube_description"]), 350)
        self.assertGreater(len(res["clips"][0]["tiktok_caption"]), 140)
        clear_key_cooldown("sk-or-exhausted-1")

    def test_word_synced_captions_zero_drift_and_single_line_medium_bottom(self):
        cues = [
            {
                "rel_start": 0.0,
                "rel_end": 2.4,
                "text": "Brother this exact moment is completely unbelievable",
                "words": [
                    {"word": "Brother", "start": 0.0, "end": 0.3},
                    {"word": "this", "start": 0.31, "end": 0.5},
                    {"word": "exact", "start": 0.52, "end": 0.8},
                    {"word": "moment", "start": 0.82, "end": 1.1},
                    {"word": "is", "start": 1.12, "end": 1.25},
                    {"word": "completely", "start": 1.28, "end": 1.8},
                    {"word": "unbelievable", "start": 1.82, "end": 2.38},
                ],
            },
            {
                "rel_start": 5.0,
                "rel_end": 6.2,
                "text": "Watch what happens next",
                "words": [
                    {"word": "Watch", "start": 5.0, "end": 5.25},
                    {"word": "what", "start": 5.26, "end": 5.45},
                    {"word": "happens", "start": 5.46, "end": 5.85},
                    {"word": "next", "start": 5.86, "end": 6.18},
                ],
            },
        ]
        pop = chunk_cues_for_reels(cues, max_words=3, max_chars=18)
        self.assertGreaterEqual(len(pop), 4)
        # Every cue respects single-line max length (never jumps vertically!) and stays locked to voice
        for c in pop:
            self.assertLessEqual(len(c.text), 22)
        self.assertAlmostEqual(pop[-1].end, 6.18, places=1)
        self.assertGreaterEqual(pop[-1].start, 5.0)

        # Verify no-facecam guard switches split_stack cleanly to single-screen & medium-bottom margin
        parts, margin_v = _build_base_layout_parts("split_stack", preset=None, no_facecam=True)
        joined = ";".join(parts)
        self.assertNotIn("[cam]", joined)
        self.assertLessEqual(margin_v, 400)
        self.assertGreaterEqual(margin_v, 320)

    def test_clip_schedule_and_rich_seo_api(self):
        pack = generate_seo_pack("Pasha", "GTA 6", "Secret Vault Found!", category="gaming")
        self.assertGreater(len(pack["youtube_description"]), 350)
        self.assertGreater(len(pack["tiktok_caption"]), 140)

        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(data_root=tmp, start_scheduler=False)
            client = TestClient(app)
            from clipforge.studio.storage import StudioStorage

            st = StudioStorage(data_root=tmp)
            vid = Path(tmp) / "c1.mp4"
            vid.write_bytes(b"mp4")
            st.upsert_clip(
                {
                    "id": "job_x_c01",
                    "title": "Test Clip #Shorts",
                    "youtube_title": "Test Clip #Shorts",
                    "youtube_description": pack["youtube_description"],
                    "tiktok_caption": pack["tiktok_caption"],
                    "video_path": str(vid),
                    "thumbnail_path": str(vid),
                }
            )
            # Without license -> MUST block with HTTP 403!
            r_locked = client.post(
                "/api/clips/job_x_c01/schedule",
                json={"platforms": ["youtube", "tiktok"], "schedule_mode": "daily_slot"},
            )
            self.assertEqual(r_locked.status_code, 403)

            # Activate valid license -> MUST unlock immediately!
            mid = get_machine_fingerprint()
            valid_key = generate_license_key("TestUser", machine_id=mid, tier="TRIAL1D", days_valid=1, version=3)
            self.assertEqual(client.post("/api/license/activate", json={"license_key": valid_key}).status_code, 200)

            r = client.post(
                "/api/clips/job_x_c01/schedule",
                json={"platforms": ["youtube", "tiktok"], "schedule_mode": "daily_slot"},
            )
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["post"]["clip_id"], "job_x_c01")
            self.assertEqual(r.json()["post"]["status"], "pending")

    def test_youtube_auth_tracker_ignores_telemetry_200_and_catches_401_oops(self):
        from clipforge.publisher.session_manager import YouTubeAuthTracker

        tr = YouTubeAuthTracker()
        # Simulate exact real-world zombie 401 session trace from YouTube Studio
        tr.record_response("https://studio.youtube.com/youtubei/v1/creator/get_channel_dashboard?alt=json", 401)
        tr.record_response("https://studio.youtube.com/youtubei/v1/att/get?alt=json", 200)
        tr.record_response("https://studio.youtube.com/youtubei/v1/notification/get_unseen_count", 200)
        tr.record_response("https://studio.youtube.com/youtubei/v1/log_event", 200)
        tr.record_response("https://studio.youtube.com/youtubei/v1/get_survey", 200)

        self.assertTrue(tr.got_401)
        self.assertFalse(tr.creator_200_seen)
        self.assertFalse(
            tr.is_dashboard_verified(
                "https://studio.youtube.com/channel/UC12345",
                "Channel dashboard Oops, something went wrong. Retry",
            )
        )

        # Even after navigation + real creator 200, "Oops, something went wrong" in DOM must still fail
        tr.reset_for_navigation()
        tr.record_response("https://studio.youtube.com/youtubei/v1/creator/get_channel_dashboard?alt=json", 200)
        self.assertFalse(
            tr.is_dashboard_verified(
                "https://studio.youtube.com/channel/UC12345",
                "Channel dashboard Oops, something went wrong.",
            )
        )

        # Genuine dashboard 200 + clean Studio DOM must verify True
        self.assertTrue(
            tr.is_dashboard_verified(
                "https://studio.youtube.com/channel/UC12345",
                "Channel dashboard · Channel analytics · Latest video performance",
            )
        )

    def test_connect_account_auto_resets_corrupted_profile_and_uses_youtube_login_url(self):
        from unittest import mock
        from clipforge.publisher import session_manager as sm

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Create a stale/corrupted youtube profile dir with NO valid state file
            stale_marker = root / "youtube" / "Default" / "stale_corrupt.bin"
            stale_marker.parent.mkdir(parents=True, exist_ok=True)
            stale_marker.write_bytes(b"corrupt_401_cookies")

            visited_urls: list[str] = []

            class _FakePage:
                url = "https://accounts.google.com/v3/signin/identifier"
                main_frame = object()

                def on(self, *_a, **_kw):
                    pass

                def bring_to_front(self):
                    pass

                def goto(self, url, **_kw):
                    visited_urls.append(url)

            class _FakeContext:
                def __init__(self):
                    self.pages = [_FakePage()]
                    self._close_cb = None

                def on(self, evt, cb):
                    if evt == "close":
                        self._close_cb = cb

                def cookies(self):
                    return []

                def close(self):
                    if self._close_cb:
                        self._close_cb()

            class _FakePW:
                def __enter__(self):
                    return self

                def __exit__(self, *_a):
                    return False

            statuses: list[tuple[str, str]] = []
            with mock.patch.object(sm, "get_sync_playwright", return_value=(lambda: _FakePW(), "patchright")):
                with mock.patch.object(sm, "launch_persistent_browser", return_value=_FakeContext()):
                    sm.connect_account(
                        root,
                        "youtube",
                        wait_seconds=1,
                        status_cb=lambda s, d: statuses.append((s, d)),
                    )

            # Corrupted stale file must have been wiped automatically before browser opened!
            self.assertFalse(stale_marker.exists())
            # Must navigate straight to Google ServiceLogin -> studio.youtube.com
            self.assertTrue(visited_urls and "accounts.google.com/ServiceLogin" in visited_urls[0])
            # Because user didn't finish login, must NOT be marked connected!
            self.assertFalse(sm.is_platform_connected(root, "youtube"))
            self.assertEqual(statuses[-1][0], "incomplete")

    def test_export_youtube_netscape_cookies_from_state_json(self):
        from clipforge.discovery.stream_finder import export_youtube_netscape_cookies

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_path = root / "youtube_state.json"
            state_path.write_text(
                json.dumps(
                    {
                        "cookies": [
                            {
                                "domain": ".youtube.com",
                                "path": "/",
                                "secure": True,
                                "expires": 1832000000.5,
                                "name": "SAPISID",
                                "value": "test_sapisid_val",
                            },
                            {
                                "domain": ".tiktok.com",
                                "path": "/",
                                "secure": True,
                                "expires": 1832000000,
                                "name": "sessionid",
                                "value": "should_be_ignored",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            ck = export_youtube_netscape_cookies(root)
            self.assertIsNotNone(ck)
            assert ck is not None
            txt = ck.read_text(encoding="utf-8")
            self.assertIn("# Netscape HTTP Cookie File", txt)
            self.assertIn(".youtube.com\tTRUE\t/\tTRUE\t1832000000\tSAPISID\ttest_sapisid_val", txt)
            self.assertNotIn("tiktok.com", txt)

    def test_openrouter_and_provider_persist_across_app_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            app1 = create_app(data_root=tmp, start_scheduler=False)
            c1 = TestClient(app1)
            r_save = c1.post(
                "/api/settings",
                json={
                    "ai_provider": "openrouter",
                    "openrouter_api_key": "sk-or-v1-test-persist-123456",
                    "gemini_api_key": "AIza-test-backup-7890",
                },
            )
            self.assertEqual(r_save.status_code, 200)

            # Simulate full EXE restart with brand-new app instance on same data_root
            app2 = create_app(data_root=tmp, start_scheduler=False)
            c2 = TestClient(app2)
            s = c2.get("/api/settings").json()
            self.assertEqual(s["ai_provider"], "openrouter")
            self.assertEqual(s["openrouter_api_key"], "sk-or-v1-test-persist-123456")
            self.assertEqual(s["gemini_api_key"], "AIza-test-backup-7890")

            ks = c2.get("/api/ai/keys/status").json()
            self.assertEqual(ks["active_provider"], "openrouter")
            self.assertEqual(ks["keys"][0]["provider"], "openrouter")
            self.assertEqual(ks["keys"][1]["provider"], "gemini")

            html = c2.get("/").text
            self.assertIn("scheduleAutoSaveSettings", html)
            self.assertIn("Save Keys", html)

    def test_seller_keygen_supports_one_day_trial_key_and_expiry(self):
        from datetime import date, timedelta
        tools_dir = str(Path(__file__).resolve().parents[1] / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        from keygen_studio import create_keygen_app

        with tempfile.TemporaryDirectory() as tmp:
            app = create_keygen_app(data_dir=tmp)
            client = TestClient(app)
            html = client.get("/").text
            self.assertIn("TRIAL1D", html)
            self.assertIn("1-Day Trial Preset", html)

            r = client.post(
                "/api/keys/issue",
                json={
                    "customer_name": "DemoTester",
                    "machine_id": "AABBCCDDEEFF",
                    "tier": "TRIAL1D",
                    "days_valid": 1,
                    "price": 0,
                    "currency": "PKR",
                },
            )
            self.assertEqual(r.status_code, 200)
            key = r.json()["entry"]["license_key"]
            self.assertIn("CF3-TRIAL1D-DEMOTESTER-AABBCCDDEEFF-", key)

            # Valid today and tomorrow; expired 2 days later
            secret = (Path(tmp) / "secret.key").read_text(encoding="utf-8").strip()
            ok_now, info_now = verify_license_key(key, machine_id="AABBCCDDEEFF", secret=secret)
            self.assertTrue(ok_now)
            self.assertEqual(info_now["tier"], "TRIAL1D")

            future_expired = date.today() + timedelta(days=3)
            ok_later, info_later = verify_license_key(
                key, machine_id="AABBCCDDEEFF", secret=secret, today=future_expired
            )
            self.assertFalse(ok_later)
            self.assertTrue(info_later.get("expired"))

    def test_instagram_and_facebook_auth_and_emoji_caption_guards(self):
        from clipforge.publisher.instagram_reels import _is_logged_out as ig_out
        from clipforge.publisher.facebook_reels import _is_fb_logged_out as fb_out

        class _P:
            def __init__(self, url):
                self.url = url

            def locator(self, _sel):
                class _L:
                    def count(self):
                        return 0

                return _L()

        self.assertTrue(ig_out(_P("https://www.instagram.com/accounts/login/")))
        self.assertTrue(ig_out(_P("https://www.instagram.com/challenge/123")))
        self.assertFalse(ig_out(_P("https://www.instagram.com/")))

        self.assertTrue(fb_out(_P("https://www.facebook.com/login.php")))
        self.assertTrue(fb_out(_P("https://www.facebook.com/checkpoint/999")))
        self.assertFalse(fb_out(_P("https://www.facebook.com/")))

    def test_brand_logo_favicon_and_startup_intro_served(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(data_root=tmp, start_scheduler=False)
            client = TestClient(app)

            r_html = client.get("/")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn('id="cf-intro"', r_html.text)
            self.assertIn("/brand/clipforge_icon.png", r_html.text)
            self.assertIn("dismissIntro", r_html.text)

            r_icon = client.get("/brand/clipforge_icon.png")
            self.assertEqual(r_icon.status_code, 200)
            self.assertGreater(len(r_icon.content), 10000)

            r_fav = client.get("/favicon.ico")
            self.assertEqual(r_fav.status_code, 200)

    def test_stream_finder_does_not_use_deprecated_tv_embedded(self):
        sf_src = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "clipforge"
            / "discovery"
            / "stream_finder.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn('"tv_embedded"', sf_src)
        self.assertIn('"android_vr"', sf_src)
        self.assertIn("_source_cache.mp4", sf_src)
        self.assertIn("progress_hooks", sf_src)
        self.assertIn("2700", sf_src)

    def test_youtube_upload_error_detector_catches_limits_and_verify_prompts(self):
        from clipforge.publisher.youtube_shorts import _check_youtube_upload_errors

        class _P:
            def __init__(self, txt):
                self._txt = txt

            def locator(self, _sel):
                txt = self._txt

                class _L:
                    def inner_text(self, timeout=800):
                        return txt

                return _L()

        self.assertIn("Daily upload limit", _check_youtube_upload_errors(_P("Daily upload limit reached")))
        self.assertIn("verification", _check_youtube_upload_errors(_P("Please verify your account first")))
        self.assertIn("Oops", _check_youtube_upload_errors(_P("Oops, something went wrong")))
        self.assertIsNone(_check_youtube_upload_errors(_P("Upload complete ... Processing will begin shortly")))

    def test_tiktok_strict_verification_rejects_unchanged_count(self):
        from clipforge.publisher.tiktok import parse_tiktok_posts_count, verify_tiktok_post_landed

        self.assertEqual(parse_tiktok_posts_count("Content\nPosts 20\nDrafts 0"), 20)
        self.assertIsNone(parse_tiktok_posts_count("Loading TikTok Studio..."))

        # Exact C-drive forensic regression: Posts 20 -> 20 with stale duplicate caption MUST return False!
        self.assertFalse(
            verify_tiktok_post_landed(
                before_count=20,
                after_count=20,
                after_body="Posts 20 Drafts 0 Highlight #1 from He was BETRAYED",
                caption="Highlight #1 from He was BETRAYED",
            )
        )
        # Posts 20 -> 21 genuinely succeeded -> True!
        self.assertTrue(
            verify_tiktok_post_landed(
                before_count=20,
                after_count=21,
                after_body="Posts 21 Drafts 0 New clip live",
                caption="New clip live",
            )
        )
        # When baseline unavailable, exact long snippet match can verify
        self.assertTrue(
            verify_tiktok_post_landed(
                before_count=None,
                after_count=None,
                after_body="uploaded video brand new viral hook title here",
                caption="brand new viral hook title here",
            )
        )

    def test_sequential_parts_splitter_exact_count_and_sentence_snap(self):
        from clipforge.discovery.parts_splitter import build_sequential_part_plans

        cues = [
            {"start_sec": 0.0, "end_sec": 58.2, "text": "Part one ending"},
            {"start_sec": 62.0, "end_sec": 122.4, "text": "Part two ending"},
            {"start_sec": 123.0, "end_sec": 178.0, "text": "Part three ending"},
        ]
        parts = build_sequential_part_plans(
            total_duration=180.0,
            video_title="Epic Documentary",
            streamer="Pasha",
            game="History",
            part_count=3,
            cues=cues,
        )
        self.assertEqual(len(parts), 3)
        self.assertEqual(parts[0]["part_label"], "Part 1/3")
        self.assertEqual(parts[2]["part_label"], "Part 3/3")
        # Interior cut should snap to cue boundary 58.2 instead of raw 60.0
        self.assertAlmostEqual(parts[0]["end_sec"], 58.2, places=1)
        self.assertAlmostEqual(parts[1]["start_sec"], 58.2, places=1)
        self.assertIn("Part 1/3", parts[0]["youtube_title"])
        self.assertIn("Part 2", parts[0]["tiktok_caption"])

        # Fixed duration mode (e.g. 60s parts on 250s video -> 5 parts covering entire timeline)
        dur_parts = build_sequential_part_plans(
            total_duration=250.0,
            video_title="Podcast Full",
            part_duration_sec=60.0,
        )
        self.assertGreaterEqual(len(dur_parts), 4)
        self.assertEqual(dur_parts[-1]["end_sec"], 250.0)

    def test_slots_for_posts_per_day_and_drip_schedule(self):
        from clipforge.studio.scheduler_worker import slots_for_posts_per_day

        self.assertEqual(len(slots_for_posts_per_day(1)), 1)
        self.assertEqual(len(slots_for_posts_per_day(2)), 2)
        self.assertEqual(len(slots_for_posts_per_day(3)), 3)
        self.assertEqual(slots_for_posts_per_day(1, ["20:00"]), ["20:00"])
        self.assertEqual(slots_for_posts_per_day(2, ["10:00", "18:00", "22:00"]), ["10:00", "18:00"])

    def test_parse_srt_text_to_cues_roundtrip(self):
        from clipforge.discovery.transcriber import parse_srt_text_to_cues, write_srt_file
        from clipforge.editor.renderer import SubtitleCue

        orig = [
            SubtitleCue(start=0.5, end=2.25, text="Assalam o Alaikum dosto"),
            SubtitleCue(start=2.5, end=5.0, text="Yeh full video caption test hai"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p = write_srt_file(orig, Path(tmp) / "test.srt")
            parsed = parse_srt_text_to_cues(p.read_text(encoding="utf-8"))
        self.assertEqual(len(parsed), 2)
        self.assertAlmostEqual(parsed[0].start, 0.5, places=2)
        self.assertEqual(parsed[0].text, "Assalam o Alaikum dosto")
        self.assertEqual(parsed[1].text, "Yeh full video caption test hai")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_render_none_template_with_bg_music_mix_real_ffmpeg(self):
        from clipforge.editor.renderer import SubtitleCue, probe_video_info, render_vertical_clip

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "src.mp4"
            bgm = tmp_path / "bgm.mp3"
            out = tmp_path / "clean_mix.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-f", "lavfi", "-i", "testsrc=duration=2:size=1280x720:rate=15",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src),
                ],
                capture_output=True,
                check=True,
            )
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=1",
                    "-c:a", "libmp3lame", str(bgm),
                ],
                capture_output=True,
                check=True,
            )
            render_vertical_clip(
                input_video=src,
                output_video=out,
                header_top="",
                header_main="",
                template_id="none",
                subtitles=[SubtitleCue(start=0.1, end=1.8, text="CLEAN NO BORDER TEST")],
                preset_speed="ultrafast",
                bg_music_path=bgm,
                bg_music_volume=0.15,
            )
            self.assertTrue(out.exists())
            info = probe_video_info(out)
            self.assertEqual(info["width"], 1080)
            self.assertEqual(info["height"], 1920)
            self.assertGreater(out.stat().st_size, 5000)

    def test_draft_crud_and_media_upload_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(data_root=tmp, start_scheduler=False)
            client = TestClient(app)

            # Activate license for protected endpoints
            mid = get_machine_fingerprint()
            valid_key = generate_license_key("DraftTester", machine_id=mid, tier="PRO", days_valid=1, version=3)
            self.assertEqual(client.post("/api/license/activate", json={"license_key": valid_key}).status_code, 200)

            # Test direct local media upload endpoint
            r_up = client.post(
                "/api/media/upload",
                files={"file": ("my_song.mp3", b"fake-mp3-bytes", "audio/mpeg")},
            )
            self.assertEqual(r_up.status_code, 200)
            self.assertTrue(Path(r_up.json()["path"]).exists())

            # Seed a draft clip with .srt sidecar
            from clipforge.studio.storage import StudioStorage

            st = StudioStorage(data_root=tmp)
            srt_file = Path(tmp) / "draft1.srt"
            srt_file.write_text("1\n00:00:00,000 --> 00:00:02,000\nOriginal caption\n", encoding="utf-8")
            vid_file = Path(tmp) / "draft1.mp4"
            vid_file.write_bytes(b"mp4-bytes")
            st.upsert_clip(
                {
                    "id": "draft_c01",
                    "title": "Old Draft Title",
                    "youtube_title": "Old YT Title",
                    "youtube_description": "Old desc",
                    "tiktok_caption": "Old tiktok",
                    "video_path": str(vid_file),
                    "thumbnail_path": str(vid_file),
                    "srt_path": str(srt_file),
                    "is_draft": True,
                }
            )

            r_get = client.get("/api/clips/draft_c01/draft")
            self.assertEqual(r_get.status_code, 200)
            self.assertIn("Original caption", r_get.json()["srt_text"])

            r_upd = client.post(
                "/api/clips/draft_c01/update-draft",
                json={
                    "youtube_title": "New Viral YT Title #Shorts",
                    "youtube_description": "Updated rich SEO description",
                    "tiktok_caption": "Updated TikTok caption #fyp",
                    "srt_text": "1\n00:00:00,000 --> 00:00:02,000\nEdited Roman Urdu caption\n",
                    "reburn": False,
                },
            )
            self.assertEqual(r_upd.status_code, 200)
            self.assertIn("Edited Roman Urdu caption", srt_file.read_text(encoding="utf-8"))
            self.assertEqual(r_upd.json()["clip"]["youtube_title"], "New Viral YT Title #Shorts")

    def test_meta_graph_verify_validation_and_webhook_helper(self):
        from unittest.mock import MagicMock, patch
        from clipforge.publisher.meta_graph import verify_meta_token
        from clipforge.studio.webhooks import emit_webhook_event

        ok_empty, msg_empty = verify_meta_token("")
        self.assertFalse(ok_empty)
        self.assertIn("empty", msg_empty.lower())

        fake_ok = MagicMock(status_code=200)
        fake_ok.json.return_value = {"id": "12345", "name": "Pasha Page"}
        with patch("clipforge.publisher.meta_graph.httpx.get", return_value=fake_ok):
            ok, msg = verify_meta_token("EAAB-test", page_id="999", ig_user_id="888")
        self.assertTrue(ok)
        self.assertIn("Pasha Page", msg)

        self.assertFalse(emit_webhook_event("", "job_done", {"clips": 3}))
        self.assertFalse(emit_webhook_event("ftp://invalid", "job_done", {}))
        with patch("clipforge.studio.webhooks.httpx.post") as mock_post:
            self.assertTrue(emit_webhook_event("https://example.com/hook", "job_done", {"clips": 3}))
            import time as _t
            for _ in range(20):
                if mock_post.called:
                    break
                _t.sleep(0.02)
            mock_post.assert_called()

    def test_full_video_download_skips_range_seeking_and_emits_realtime_percent(self):
        from unittest.mock import patch
        from clipforge.discovery import stream_finder as sf

        events: list[tuple[float, str]] = []
        hook = sf._make_ytdlp_progress_hook(None, lambda pct, msg: events.append((pct, msg)))
        hook({"status": "downloading", "downloaded_bytes": 50 * 1024 * 1024, "total_bytes": 100 * 1024 * 1024, "speed": 5 * 1024 * 1024, "eta": 10})
        hook({"status": "finished"})
        self.assertGreaterEqual(len(events), 2)
        self.assertAlmostEqual(events[0][0], 50.0, places=0)
        self.assertIn("50%", events[0][1])
        self.assertEqual(events[-1][0], 100.0)

        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "full.mp4"
            with patch.object(sf, "download_full_source", return_value=out_file) as mock_full:
                res = sf.download_segment(
                    url="https://youtu.be/0pr9mfb6dA0",
                    start_ts="00:00:00",
                    end_ts="00:41:11",
                    output_file=out_file,
                    source_duration_sec=2471.0,
                )
            mock_full.assert_called_once()
            self.assertEqual(res, out_file)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_render_vertical_clip_emits_realtime_ffmpeg_progress(self):
        from clipforge.editor.renderer import SubtitleCue, render_vertical_clip

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tp = Path(tmp)
            src = tp / "src.mp4"
            out = tp / "out.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=duration=2:size=1280x720:rate=15",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src),
                ],
                capture_output=True,
                check=True,
            )
            updates: list[tuple[float, str]] = []
            render_vertical_clip(
                input_video=src,
                output_video=out,
                header_top="",
                header_main="",
                template_id="none",
                subtitles=[SubtitleCue(start=0.1, end=1.8, text="REALTIME PROGRESS")],
                preset_speed="ultrafast",
                progress_cb=lambda p, m: updates.append((p, m)),
            )
            self.assertTrue(out.exists())
            self.assertGreaterEqual(len(updates), 2)
            self.assertEqual(updates[0][0], 0.0)
            self.assertEqual(updates[-1][0], 100.0)

    def test_romanizer_caps_large_batches_and_reports_progress(self):
        from unittest.mock import patch
        from clipforge.discovery.roman_urdu import romanize_cues_if_needed

        cues = [{"text": f"यह हिंदी लाइन नंबर {i} है"} for i in range(130)]
        prog: list[tuple[float, str]] = []
        with patch("clipforge.discovery.roman_urdu._romanize_batch_via_ai", return_value=["yeh line"] * 60) as mock_b:
            out = romanize_cues_if_needed(cues, api_key="fake-key", provider="openrouter", progress_cb=lambda p, m: prog.append((p, m)))
        self.assertEqual(len(out), 130)
        # 130 lines with batch_size=60 -> only 3 calls (instead of 11 calls with old batch_size=12!)
        self.assertEqual(mock_b.call_count, 3)
        self.assertGreaterEqual(len(prog), 3)
        self.assertEqual(prog[-1][0], 100.0)

    def test_universal_roman_urdu_strips_hindi_urdu_tamil_from_plan_and_keeps_english(self):
        from clipforge.discovery.roman_urdu import ensure_roman_urdu_plan, ensure_roman_urdu_text, has_non_latin_indic_urdu

        # English stays 100% untouched
        self.assertEqual(ensure_roman_urdu_text("Wait for the INSANE ending! #Shorts"), "Wait for the INSANE ending! #Shorts")

        # Hindi + Urdu + Tamil all detected and cleanly transliterated (ZERO tofu boxes!)
        plan = {
            "header_top": "लाइव • पासहा",
            "header_main": "एरोगेंट था तो वो उसकी बात",
            "hook": "वह नहीं सुनता था और फिर शिनीगामी आ गया",
            "youtube_title": "एरोगेंट था तो वो उसकी बात #Shorts",
            "youtube_description": "یہ اردو کہانی ہے #वायरल",
            "tiktok_caption": "நண்பா இது செம வீடியோ #fyp",
            "instagram_caption": "Watch till end!",
        }
        cleaned = ensure_roman_urdu_plan(plan, api_key="", language_mode="auto")
        for k, v in cleaned.items():
            self.assertFalse(has_non_latin_indic_urdu(str(v)), msg=f"Leftover non-Latin script in {k}: {v}")
        self.assertEqual(cleaned["instagram_caption"], "Watch till end!")

    def test_youtube_uploader_does_not_press_bare_escape_inside_dialog(self):
        yt_src = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "clipforge"
            / "publisher"
            / "youtube_shorts.py"
        ).read_text(encoding="utf-8")
        # Regression guard: bare Escape closed ytcp-uploads-dialog into a minimized Draft toast!
        self.assertNotIn('page.keyboard.press("Escape")', yt_src)
        self.assertIn("ytcp-uploads-dialog #dialog-title", yt_src)
        self.assertIn("Edit draft", yt_src)

    def test_openrouter_discovery_excludes_non_text_models(self):
        from unittest.mock import MagicMock, patch
        from clipforge.ai.gemini_analyzer import discover_openrouter_free_models

        fake_resp = MagicMock(status_code=200)
        fake_resp.json.return_value = {
            "data": [
                {"id": "google/lyria-4", "pricing": {"prompt": "0", "completion": "0"}},
                {"id": "openai/whisper-free", "pricing": {"prompt": "0", "completion": "0"}},
                {"id": "meta-llama/llama-3.3-70b-instruct:free", "pricing": {"prompt": "0", "completion": "0"}},
            ]
        }
        with patch("clipforge.ai.gemini_analyzer.httpx.get", return_value=fake_resp):
            models = discover_openrouter_free_models("sk-or-test")
        self.assertNotIn("google/lyria-4", models)
        self.assertNotIn("openai/whisper-free", models)
        self.assertIn("meta-llama/llama-3.3-70b-instruct:free", models)

    def test_resolve_local_whisper_model_avoids_huggingface_429(self):
        from clipforge.discovery.transcriber import resolve_local_whisper_model

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            direct = root / "faster-whisper-tiny"
            direct.mkdir(parents=True)
            (direct / "model.bin").write_bytes(b"weights")
            (direct / "config.json").write_text("{}", encoding="utf-8")
            self.assertEqual(resolve_local_whisper_model("tiny", download_root=root), direct)

            hf_snap = root / "hf" / "models--Systran--faster-whisper-tiny" / "snapshots" / "abc123"
            hf_snap.mkdir(parents=True)
            (hf_snap / "model.bin").write_bytes(b"weights")
            (hf_snap / "config.json").write_text("{}", encoding="utf-8")
            self.assertEqual(resolve_local_whisper_model("tiny", download_root=root / "hf"), hf_snap)

    def test_tiktok_waits_for_editor_hydration_and_guards_10min_limit(self):
        tt_src = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "clipforge"
            / "publisher"
            / "tiktok.py"
        ).read_text(encoding="utf-8")
        self.assertIn("range(38)", tt_src)
        self.assertIn("v_dur > 605.0", tt_src)
        self.assertIn("tiktok_debug_fail.png", tt_src)
        # Bare Escape inside DraftEditor can close popups unexpectedly; we blur safely instead
        self.assertNotIn('page.keyboard.press("Escape")', tt_src)

    def test_stream_finder_keeps_cookies_for_web_safari_and_distinguishes_age_gate(self):
        from unittest.mock import patch
        from clipforge.discovery import stream_finder as sf

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "youtube_state.json").write_text(
                json.dumps({"cookies": [{"domain": ".youtube.com", "path": "/", "secure": True, "expires": 1900000000, "name": "SID", "value": "tok"}]}),
                encoding="utf-8",
            )
            seen_clients: list[tuple[bool, list[str] | None]] = []

            class _FakeYDL:
                def __init__(self, opts):
                    self.opts = opts

                def __enter__(self):
                    return self

                def __exit__(self, *_a):
                    return False

            def _action(ydl):
                pc = ((ydl.opts.get("extractor_args") or {}).get("youtube") or {}).get("player_client")
                seen_clients.append((bool(ydl.opts.get("cookiefile")), pc))
                raise RuntimeError("ERROR: [youtube] v4u6ag51rnE: Sign in to confirm your age. This video may be inappropriate for some users.")

            import yt_dlp
            with patch.object(yt_dlp, "YoutubeDL", _FakeYDL):
                with self.assertRaises(RuntimeError) as ctx:
                    sf._run_ytdlp_with_resilience({"skip_download": True}, _action, sessions_dir=root)

            # Must try web_safari+cookies and mweb+cookies BEFORE cookieless fallbacks!
            self.assertIn((True, ["web_safari"]), seen_clients)
            self.assertIn((True, ["mweb"]), seen_clients)
            # Must report age-restricted accurately, NOT false "not a bot"!
            self.assertIn("age-restricted", str(ctx.exception).lower())
            self.assertNotIn("not a bot", str(ctx.exception).lower())

    def test_atomic_json_write_and_legacy_null_migration(self):
        from clipforge.studio.storage import StudioStorage

        with tempfile.TemporaryDirectory() as tmp:
            st = StudioStorage(data_root=tmp)
            # Simulate legacy settings.json with null v3.2 fields
            st.settings_file.write_text(
                json.dumps({"ai_provider": "openrouter", "caption_language_mode": None, "posts_per_day": None}),
                encoding="utf-8",
            )
            loaded = st.load_settings()
            self.assertEqual(loaded["ai_provider"], "openrouter")
            self.assertEqual(loaded["caption_language_mode"], "auto")
            self.assertEqual(loaded["posts_per_day"], 2)

            # Atomic job history persistence
            st.append_job_history({"id": "j1", "status": "completed"})
            st.append_job_history({"id": "j2", "status": "failed"})
            hist = st.list_job_history()
            self.assertEqual([h["id"] for h in hist], ["j2", "j1"])
            self.assertFalse(list(Path(tmp).glob("*.tmp")))

    def test_platform_browser_lock_serializes_access(self):
        from clipforge.publisher.session_manager import is_platform_browser_busy, platform_browser_lock

        with platform_browser_lock("youtube", timeout=2.0):
            self.assertTrue(is_platform_browser_busy("youtube"))
            self.assertFalse(is_platform_browser_busy("tiktok"))
            with self.assertRaises(RuntimeError):
                with platform_browser_lock("youtube", timeout=0.05):
                    pass
        self.assertFalse(is_platform_browser_busy("youtube"))

    def test_ai_analyzer_reports_explicit_fallback_reason(self):
        from unittest.mock import patch
        from clipforge.ai.gemini_analyzer import analyze_transcript_for_clips

        cues = [{"start_sec": 0.0, "end_sec": 45.0, "text": "Insane clutch moment!"}]
        with patch("clipforge.ai.gemini_analyzer.discover_openrouter_free_models", return_value=["openrouter/free"]), \
             patch("clipforge.ai.gemini_analyzer.httpx.post", side_effect=TimeoutError("slow")):
            res = analyze_transcript_for_clips(
                cues=cues,
                video_title="Test",
                streamer="Pasha",
                game="GTA 6",
                clip_count=1,
                total_duration=90.0,
                key_pool=[{"provider": "openrouter", "api_key": "sk-or-timeout-test", "label": "OR #1"}],
            )
        self.assertEqual(res["engine"], "local-fallback")
        self.assertIn("TimeoutError", res.get("fallback_reason", ""))

    def test_scheduler_retry_failed_only_skips_already_posted_youtube(self):
        from unittest.mock import patch
        from clipforge.studio.scheduler_worker import SchedulerWorker
        from clipforge.studio.storage import StudioStorage

        with tempfile.TemporaryDirectory() as tmp:
            st = StudioStorage(data_root=tmp)
            media = Path(tmp) / "c.mp4"
            media.write_bytes(b"mp4")
            post = st.upsert_scheduled_post(
                {
                    "id": "sched_partial_1",
                    "media_path": str(media),
                    "caption": "Test caption",
                    "platforms": ["youtube", "tiktok"],
                    "scheduled_at": "2026-12-20T17:00",
                    "status": "partial",
                    "results": {
                        "youtube": {"status": "posted", "detail": "Posted automatically"},
                        "tiktok": {"status": "failed", "detail": "Timeout"},
                    },
                }
            )
            worker = SchedulerWorker(storage=st)
            with patch("clipforge.studio.scheduler_worker.is_platform_connected", return_value=True), \
                 patch("clipforge.studio.scheduler_worker.publish_youtube_short") as mock_yt, \
                 patch("clipforge.studio.scheduler_worker.publish_tiktok", return_value=True) as mock_tt:
                saved = worker.publish_post_item(post, only_failed=True)
            mock_yt.assert_not_called()
            mock_tt.assert_called_once()
            self.assertEqual(saved["status"], "posted")
            self.assertEqual(saved["results"]["youtube"]["status"], "posted")
            self.assertEqual(saved["results"]["tiktok"]["status"], "posted")

    def test_v4_diagnostics_modular_ui_zero_emojis_and_delete_clip(self):
        import re
        from clipforge import __version__

        self.assertEqual(__version__, "4.2.0")
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(data_root=tmp, start_scheduler=False)
            c = TestClient(app)

            # Modular v4.0 assets served cleanly
            r_html = c.get("/")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("/ui/styles.css", r_html.text)
            self.assertIn("/ui/icons.js", r_html.text)
            self.assertIn("/ui/app.js", r_html.text)
            self.assertEqual(c.get("/ui/styles.css").status_code, 200)
            self.assertEqual(c.get("/ui/icons.js").status_code, 200)
            self.assertEqual(c.get("/ui/app.js").status_code, 200)

            # Zero emojis in v4.0 shell HTML!
            emojis = re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", r_html.text)
            self.assertEqual(emojis, [], f"Unexpected emojis left in v4.0 UI shell: {emojis}")

            # Health & Diagnostics expose __version__ dynamically
            self.assertEqual(c.get("/api/health").json()["version"], __version__)
            diag = c.get("/api/system/diagnostics").json()
            self.assertEqual(diag["version"], __version__)
            self.assertIn("disk_free_gb", diag)
            self.assertIn("whisper_offline", diag)
            self.assertIn("accounts", diag)

            # Delete clip & proofs endpoint
            from clipforge.studio.storage import StudioStorage
            st = StudioStorage(data_root=tmp)
            vid = Path(tmp) / "clip_01.mp4"
            vid.write_bytes(b"mp4")
            (Path(tmp) / "clip_01_tiktok_proof.png").write_bytes(b"PNGDATA")
            st.upsert_clip({"id": "del_c01", "video_path": str(vid), "thumbnail_path": str(vid)})
            proofs = c.get("/api/clips/del_c01/proofs").json()["proofs"]
            self.assertEqual(len(proofs), 1)
            self.assertEqual(c.get(proofs[0]["url"]).status_code, 200)
            self.assertEqual(c.delete("/api/clips/del_c01").status_code, 200)
            self.assertIsNone(st.get_clip("del_c01"))


if __name__ == "__main__":
    unittest.main()
