"""Regression TDD tests for ClipForge Studio v4.1 real-world bugs."""

from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from clipforge.discovery.stream_finder import _prioritize_vtt_files, download_segment
from clipforge.discovery.transcriber import (
    chunk_cues_for_reels,
    sanitize_subtitle_cues,
    write_ass_file,
)
from clipforge.editor.renderer import SubtitleCue
from clipforge.publisher.session_manager import launch_persistent_browser
from clipforge.studio.scheduler_worker import SchedulerWorker
from clipforge.studio.server import create_app
from clipforge.studio.storage import StudioStorage


class TestV41Fixes(unittest.TestCase):
    def test_sanitize_and_chunk_prevent_overlapping_and_blink_cues(self):
        # Exact overlapping Whisper word timestamps from user's clip_02_street_neon.srt bug
        raw = [
            {
                "rel_start": 30.0,
                "rel_end": 31.95,
                "text": "TOH TOPPER HAI PICH AA TOH LO LOO HAIN",
                "words": [
                    {"word": "TOH", "start": 30.0, "end": 30.4},
                    {"word": "TOPPER", "start": 30.4, "end": 30.9},
                    {"word": "HAI", "start": 30.9, "end": 31.35},
                    {"word": "PICH", "start": 31.36, "end": 31.38},
                    {"word": "AA", "start": 31.36, "end": 31.40},
                    {"word": "TOH", "start": 31.36, "end": 31.44},
                    {"word": "LO", "start": 31.36, "end": 31.55},
                    {"word": "LOO", "start": 31.55, "end": 31.75},
                    {"word": "HAIN", "start": 31.75, "end": 31.95},
                ],
            },
            {
                "rel_start": 33.2,
                "rel_end": 37.0,
                "text": "..PHOSPHORUS YAAD JO HAI HAI KE",
                "words": [
                    {"word": "..PHOSPHORUS", "start": 33.2, "end": 33.25},
                    {"word": "YAAD", "start": 33.2, "end": 33.30},
                    {"word": "JO", "start": 33.2, "end": 33.42},
                    {"word": "HAI", "start": 33.2, "end": 33.42},
                    {"word": "HAI", "start": 33.2, "end": 33.42},
                    {"word": "KE", "start": 33.2, "end": 33.42},
                ],
            },
        ]
        cues = chunk_cues_for_reels(raw, max_words=3, max_chars=18)
        self.assertGreaterEqual(len(cues), 2)
        for i in range(len(cues)):
            self.assertGreaterEqual(cues[i].end - cues[i].start, 0.20, f"Cue blinked too short: {cues[i]}")
            self.assertFalse(cues[i].text.startswith(".."), f"Stutter junk left in cue: {cues[i]}")
            if i > 0:
                self.assertGreaterEqual(
                    cues[i].start,
                    cues[i - 1].end,
                    f"Overlapping cues cause vertical jumping: {cues[i-1]} vs {cues[i]}",
                )

        # Direct sanitize test on overlapping SubtitleCue inputs
        dirty = [
            SubtitleCue(start=1.0, end=1.05, text="BLINK"),
            SubtitleCue(start=1.0, end=2.0, text="OVERLAP"),
        ]
        clean = sanitize_subtitle_cues(dirty)
        self.assertGreaterEqual(clean[0].end - clean[0].start, 0.20)
        if len(clean) > 1:
            self.assertGreaterEqual(clean[1].start, clean[0].end)

    def test_ass_uses_fixed_pos_and_non_overlapping_dialogue_without_scale_wobble(self):
        with tempfile.TemporaryDirectory() as tmp:
            ass_path = Path(tmp) / "steady.ass"
            cues = [
                SubtitleCue(
                    start=1.0,
                    end=2.2,
                    text="DSA YA AI",
                    word_timings=(("DSA", 1.0, 1.4), ("YA", 1.4, 1.8), ("AI", 1.8, 2.2)),
                ),
                SubtitleCue(
                    start=2.0,  # deliberately overlapping input
                    end=3.0,
                    text="SEEKHEIN BHAI",
                    word_timings=(("SEEKHEIN", 2.0, 2.5), ("BHAI", 2.5, 3.0)),
                ),
            ]
            write_ass_file(cues, ass_path, highlight_color="#FACC15", margin_v=365)
            content = ass_path.read_text(encoding="utf-8")
            self.assertIn(r"\an2\pos(540,1555)", content)
            self.assertNotIn(r"\fscx108", content)

            # Verify zero overlapping Dialogue intervals
            def _to_s(ts: str) -> float:
                h, m, s = ts.split(":")
                return int(h) * 3600 + int(m) * 60 + float(s)

            prev_end = -1.0
            for ln in content.splitlines():
                if ln.startswith("Dialogue:"):
                    parts = ln.split(",", 3)
                    s, e = _to_s(parts[1]), _to_s(parts[2])
                    self.assertGreaterEqual(s, prev_end - 1e-6, f"ASS Dialogue overlap: {ln}")
                    self.assertGreater(e, s)
                    prev_end = e

    def test_vtt_priority_prefers_hindi_and_urdu_over_english(self):
        files = [Path("subs.en.vtt"), Path("subs.hi.vtt"), Path("subs.ur.vtt")]
        ranked_auto = _prioritize_vtt_files(files, preferred_lang="hi", language_mode="auto")
        self.assertEqual(ranked_auto[0].name, "subs.hi.vtt")
        ranked_ur = _prioritize_vtt_files(files, preferred_lang="ur", language_mode="auto")
        self.assertEqual(ranked_ur[0].name, "subs.ur.vtt")
        ranked_en = _prioritize_vtt_files(files, preferred_lang="hi", language_mode="english")
        self.assertEqual(ranked_en[0].name, "subs.en.vtt")

    def test_download_segment_fallback_has_no_yt_hook_nameerror(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "clip.mp4"
            call_count = {"n": 0}

            def _fake_resilience(opts, action_fn, sessions_dir=None, progress_cb=None):
                call_count["n"] += 1
                if call_count["n"] == 1:
                    raise RuntimeError("range failed")
                # Second call is full-source compact fallback — hooks must be callable with no NameError
                self.assertIn("progress_hooks", opts)
                for hook in opts["progress_hooks"]:
                    hook({"status": "finished"})
                raise RuntimeError("fallback simulated stop")

            with patch("clipforge.discovery.stream_finder._run_ytdlp_with_resilience", side_effect=_fake_resilience):
                with self.assertRaises(RuntimeError) as ctx:
                    download_segment("https://youtu.be/test123", "00:00:00", "00:00:45", out_file, source_duration_sec=300)
                self.assertNotIn("_yt_hook", str(ctx.exception))

    def test_launch_browser_does_not_mask_chrome_lock_with_missing_chromium(self):
        fake_pw = MagicMock()

        def _fake_launch(**kwargs):
            ch = kwargs.get("channel")
            if ch in ("chrome", "msedge"):
                raise RuntimeError("TargetClosedError: Opening in existing browser session / profile locked")
            raise RuntimeError("Executable doesn't exist at .local-browsers\\chromium-1248\\chrome.exe")

        fake_pw.chromium.launch_persistent_context.side_effect = _fake_launch
        with tempfile.TemporaryDirectory() as tmp:
            with patch("clipforge.publisher.session_manager.time.sleep"):
                with self.assertRaises(RuntimeError) as ctx:
                    launch_persistent_browser(fake_pw, tmp, headless=True, browser_channel="auto")
            msg = str(ctx.exception)
            self.assertIn("profile locked", msg.lower())
            self.assertNotIn("chromium-1248", msg)

    def test_scheduler_syncs_results_to_library_and_reschedule_endpoint_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            media = data_dir / "clip_01.mp4"
            media.write_bytes(b"fake")
            storage = StudioStorage(data_root=data_dir)
            storage.upsert_clip(
                {
                    "id": "job_x_c01",
                    "job_id": "job_x",
                    "title": "Test Clip",
                    "video_path": str(media),
                    "thumbnail_path": str(data_dir / "t.jpg"),
                    "srt_path": str(data_dir / "c.srt"),
                    "youtube_title": "Test YT",
                    "youtube_description": "Desc",
                    "tiktok_caption": "Cap",
                    "uploaded": False,
                    "uploads": {},
                }
            )
            post = storage.upsert_scheduled_post(
                {
                    "id": "sched_test1",
                    "clip_id": "job_x_c01",
                    "media_path": str(media),
                    "media_name": "clip_01.mp4",
                    "caption": "Cap",
                    "platforms": ["youtube", "tiktok"],
                    "schedule_mode": "custom",
                    "scheduled_at": (datetime.now() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"),
                    "status": "pending",
                    "results": {},
                }
            )
            worker = SchedulerWorker(storage)
            with (
                patch("clipforge.studio.scheduler_worker.is_platform_connected", return_value=True),
                patch("clipforge.studio.scheduler_worker.publish_youtube_short", return_value=True),
                patch("clipforge.studio.scheduler_worker.publish_tiktok", return_value=False),
            ):
                saved = worker.publish_post_item(post)
            self.assertEqual(saved["status"], "partial")
            clip = storage.get_clip("job_x_c01")
            self.assertTrue(clip["uploaded"])
            self.assertEqual(clip["uploads"]["youtube"]["status"], "uploaded")
            self.assertEqual(clip["uploads"]["tiktok"]["status"], "failed")

            # Verify PUT /api/schedule/{id} updates scheduled_at cleanly
            from clipforge.studio.licensing import generate_license_key, get_machine_fingerprint

            mid = get_machine_fingerprint()
            app = create_app(data_root=data_dir)
            client = TestClient(app)
            with patch("clipforge.studio.server.verify_license_key", return_value=(True, {"tier": "LIFETIME", "customer": "Test", "machine": mid, "expires_at": "LIFETIME", "license_key": "CF3-TEST", "reason": "ok"})):
                storage.save_license({"license_key": "CF3-TEST"})
                new_time = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT18:30")
                res = client.put("/api/schedule/sched_test1", json={"scheduled_at": new_time, "platforms": ["tiktok"]})
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json()["post"]["scheduled_at"], new_time)
                self.assertEqual(res.json()["post"]["status"], "pending")


if __name__ == "__main__":
    unittest.main()
