import json
import unittest
from unittest.mock import patch

from clipforge.ai.gemini_analyzer import (
    analyze_transcript_for_clips,
    verify_ai_api_key,
)


class _FakeResp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


class TestMultiProviderAI(unittest.TestCase):
    def test_verify_groq_and_openrouter_and_gemini(self):
        with patch("clipforge.ai.gemini_analyzer.httpx.post") as mock_post:
            mock_post.return_value = _FakeResp(
                200,
                {"choices": [{"message": {"content": "OK"}}]},
            )
            ok_g, msg_g = verify_ai_api_key("groq", "gsk_test_12345")
            self.assertTrue(ok_g)
            self.assertIn("groq", msg_g.lower())

            ok_o, msg_o = verify_ai_api_key("openrouter", "sk-or-test-12345")
            self.assertTrue(ok_o)
            self.assertIn("openrouter", msg_o.lower())

    def test_analyze_transcript_with_groq_returns_requested_clips(self):
        fake_cues = [
            {"start_sec": 4.0, "text": "Oh no way what a clutch play!"},
            {"start_sec": 48.0, "text": "Chat going wild right now!"},
        ]
        ai_json = json.dumps(
            {
                "clips": [
                    {
                        "start_sec": 2,
                        "end_sec": 40,
                        "hook": "Insane clutch moment!",
                        "header_main": "CLUTCH OF THE YEAR",
                        "reason": "High hype",
                        "youtube_title": "Insane Clutch #Shorts",
                        "youtube_description": "Epic play #shorts",
                        "tiktok_caption": "Wait for the end #fyp",
                        "instagram_caption": "Clutch play #reels",
                    }
                ]
            }
        )
        with patch("clipforge.ai.gemini_analyzer.httpx.post") as mock_post:
            mock_post.return_value = _FakeResp(
                200,
                {"choices": [{"message": {"content": ai_json}}]},
            )
            res = analyze_transcript_for_clips(
                cues=fake_cues,
                video_title="Ranked Stream",
                streamer="Pasha",
                game="Valorant",
                clip_count=1,
                total_duration=120.0,
                api_key="gsk_test_key",
                provider="groq",
            )
            self.assertTrue(res["engine"].startswith("groq:"))
            self.assertEqual(len(res["clips"]), 1)
            self.assertEqual(res["clips"][0]["hook"], "Insane clutch moment!")

    def test_short_video_local_fallback_respects_actual_duration(self):
        # A 32s source video must never produce clip end_sec > 32.0
        res = analyze_transcript_for_clips(
            cues=[],
            video_title="ShortTest",
            streamer="Creator",
            game="Test",
            clip_count=2,
            total_duration=32.0,
            api_key="",
        )
        self.assertEqual(len(res["clips"]), 2)
        for clip in res["clips"]:
            self.assertLessEqual(clip["end_sec"], 32.0)
            self.assertGreater(clip["end_sec"], clip["start_sec"])


if __name__ == "__main__":
    unittest.main()
