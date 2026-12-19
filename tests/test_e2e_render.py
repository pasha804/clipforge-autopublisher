import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

from clipforge.editor.renderer import SubtitleCue, build_template_filter_complex, probe_video_info, render_vertical_clip
from clipforge.editor.templates import list_templates
from clipforge.studio.server import create_app


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required for E2E test")
class TestEndToEndPipeline(unittest.TestCase):
    def test_all_seven_templates_execute_cleanly_in_real_ffmpeg(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "src.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=duration=1:size=1280x720:rate=15",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src),
                ],
                capture_output=True,
                check=True,
            )
            subs = [SubtitleCue(start=0.0, end=0.9, text="VIRAL CAPTION TEST")]
            for tmpl in list_templates():
                out_jpg = tmp_path / f"{tmpl.id}.jpg"
                fc = build_template_filter_complex(
                    template_id=tmpl.id,
                    header_top="STREAMER STUDIO",
                    header_main=tmpl.name.upper(),
                    subtitles=subs,
                    has_audio=False,
                )
                proc = subprocess.run(
                    ["ffmpeg", "-y", "-i", str(src), "-filter_complex", fc, "-map", "[v]", "-vframes", "1", str(out_jpg)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, msg=f"Template {tmpl.id} FFmpeg error: {proc.stderr}")
                self.assertTrue(out_jpg.exists())

    def test_local_mp4_to_rendered_1080x1920_clip_with_captions_and_dashboard(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_path = Path(tmp)
            sample_mp4 = tmp_path / "sample_source.mp4"

            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=duration=4:size=1280x720:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(sample_mp4),
                ],
                capture_output=True,
                check=True,
            )

            mock_cues = [
                {"rel_start": 0.2, "rel_end": 1.8, "start_sec": 0.2, "end_sec": 1.8, "text": "Police chasing right now"},
                {"rel_start": 2.0, "rel_end": 3.6, "start_sec": 2.0, "end_sec": 3.6, "text": "Wait for the taxi escape"},
            ]

            app = create_app(data_root=tmp_path / "data")
            client = TestClient(app)

            from clipforge.studio.licensing import generate_license_key, get_machine_fingerprint

            # Activate valid license before calling protected /api/jobs endpoint
            lic_key = generate_license_key("E2ETest", machine_id=get_machine_fingerprint(), tier="PRO", days_valid=1, version=3)
            self.assertEqual(client.post("/api/license/activate", json={"license_key": lic_key}).status_code, 200)

            client.post(
                "/api/settings",
                json={
                    "gemini_api_key": "",
                    "storage_dir": str(tmp_path / "clips_out"),
                    "auto_upload_first_clip": False,
                    "auto_upload_platforms": ["youtube", "tiktok"],
                    "browser_channel": "auto",
                },
            )

            with patch("clipforge.studio.pipeline_runner.transcribe_video_local", return_value=mock_cues):
                r_job = client.post(
                    "/api/jobs",
                    json={
                        "source_url": str(sample_mp4),
                        "template_id": "cyber_gamer",
                        "clip_count": 1,
                        "streamer": "TestCreator",
                        "game": "DemoGame",
                        "auto_upload_first": False,
                    },
                )
                self.assertEqual(r_job.status_code, 200)
                job_id = r_job.json()["job_id"]

                final_job = None
                for _ in range(45):
                    time.sleep(0.5)
                    rj = client.get(f"/api/jobs/{job_id}").json()
                    if rj["status"] in {"completed", "failed"}:
                        final_job = rj
                        break

            self.assertIsNotNone(final_job, "Job did not finish in time")
            self.assertEqual(final_job["status"], "completed", msg=f"Job failed: {final_job}")
            self.assertEqual(len(final_job["created_clips"]), 1)

            clips = client.get("/api/clips").json()["clips"]
            self.assertEqual(len(clips), 1)
            clip = clips[0]
            out_mp4 = Path(clip["video_path"])
            self.assertTrue(out_mp4.exists())
            self.assertTrue(Path(clip["thumbnail_path"]).exists())
            self.assertTrue(Path(clip["srt_path"]).exists())
            self.assertTrue(Path(clip["post_pack_path"]).exists())

            info = probe_video_info(out_mp4)
            self.assertEqual(info["width"], 1080)
            self.assertEqual(info["height"], 1920)

    def test_render_vertical_clip_circular_neon_bubble_and_broadcast_overlays(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "src.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=duration=1.5:size=1280x720:rate=15",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src),
                ],
                capture_output=True,
                check=True,
            )
            subs = [SubtitleCue(start=0.0, end=1.2, text="YEH EK HABIT SAB BADAL DEGI")]
            for tid in ("neon_bubble", "hook_card", "breaking_news", "cinematic_noir"):
                out_mp4 = tmp_path / f"{tid}.mp4"
                render_vertical_clip(
                    input_video=src,
                    output_video=out_mp4,
                    header_top="PASHA_DEV · STUDIO",
                    header_main="PRO CLIPPING ENGINE",
                    template_id=tid,
                    subtitles=subs,
                    preset_speed="ultrafast",
                )
                self.assertTrue(out_mp4.exists())
                info = probe_video_info(out_mp4)
                self.assertEqual(info["width"], 1080)
                self.assertEqual(info["height"], 1920)


if __name__ == "__main__":
    unittest.main()
