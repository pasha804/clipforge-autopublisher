import tempfile
import unittest
from pathlib import Path

from clipforge.discovery.transcriber import slice_cues_for_window, chunk_cues_for_reels, write_srt_file
from clipforge.ai.gemini_analyzer import analyze_transcript_for_clips, compress_transcript_for_llm


class TestTranscriberAndGemini(unittest.TestCase):
    def test_slice_and_chunk_cues_produces_relative_pop_captions(self):
        cues = [
            {"start": "00:00:05.000", "end": "00:00:09.000", "start_sec": 5.0, "text": "unrelated intro"},
            {"start": "00:01:02.000", "end": "00:01:08.000", "start_sec": 62.0, "text": "police are coming right now run fast everybody"},
            {"start": "00:01:10.000", "end": "00:01:14.000", "start_sec": 70.0, "text": "get inside the yellow taxi quickly"},
        ]
        sliced = slice_cues_for_window(cues, clip_start_sec=60.0, clip_end_sec=80.0)
        self.assertEqual(len(sliced), 2)
        self.assertAlmostEqual(sliced[0]["rel_start"], 2.0)

        pop_cues = chunk_cues_for_reels(sliced, max_words=4)
        self.assertGreaterEqual(len(pop_cues), 3)
        for pc in pop_cues:
            self.assertLessEqual(len(pc.text.split()), 4)
            self.assertGreater(pc.end, pc.start)

        with tempfile.TemporaryDirectory() as tmp:
            srt = write_srt_file(pop_cues, Path(tmp) / "clip.srt")
            self.assertTrue(srt.exists())
            content = srt.read_text(encoding="utf-8")
            self.assertIn("-->", content)

    def test_compress_transcript_bounds_character_budget(self):
        long_cues = [{"start_sec": float(i * 10), "text": f"line number {i} with extra words"} for i in range(500)]
        compressed = compress_transcript_for_llm(long_cues, max_chars=2500)
        self.assertLessEqual(len(compressed), 2600)

    def test_analyze_transcript_falls_back_cleanly_without_api_key(self):
        cues = [
            {"start": "00:00:10.000", "end": "00:00:14.000", "start_sec": 10.0, "text": "Police chase right now! Run!!"},
            {"start": "00:04:00.000", "end": "00:04:05.000", "start_sec": 240.0, "text": "We are rich! Cash cash cash!!"},
            {"start": "00:08:20.000", "end": "00:08:26.000", "start_sec": 500.0, "text": "Omg jumpscare! What happened bro?!"},
        ]
        res = analyze_transcript_for_clips(
            cues=cues,
            video_title="GTA 6 Crazy Stream",
            streamer="StreamerX",
            game="GTA 6",
            clip_count=2,
            total_duration=600.0,
            api_key="",
        )
        self.assertEqual(res["engine"], "local-fallback")
        self.assertEqual(len(res["clips"]), 2)
        for clip in res["clips"]:
            self.assertGreater(clip["end_sec"], clip["start_sec"])
            self.assertIn("youtube_title", clip)
            self.assertIn("tiktok_caption", clip)


if __name__ == "__main__":
    unittest.main()
