"""Regression TDD tests for ClipForge Studio v4.2 (YouTube title/desc isolation, OpenRouter NoneType/speed, TikTok retry, Queue badge sync)."""

from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from clipforge.ai import gemini_analyzer
from clipforge.discovery import roman_urdu
from clipforge.publisher.seo_pack import generate_seo_pack
from clipforge.publisher.tiktok import verify_tiktok_post_landed
from clipforge.publisher.youtube_shorts import _sanitize_yt_title_and_desc


class TestV42Fixes(unittest.TestCase):
    def test_youtube_title_and_desc_never_exceed_limit_or_leak_newlines(self):
        long_title = "Daddy Vyuk: " + "But use andar se pata hai ki usne sahi kara hai aur han kahan ja rahe hain y " * 2 + "#Shorts #DaddyVyuk"
        desc = "First line of desc\n\nSecond paragraph"
        t, d = _sanitize_yt_title_and_desc(long_title, desc)
        self.assertLessEqual(len(t), 95)
        self.assertNotIn("\n", t)
        self.assertNotIn("<", t)
        self.assertNotIn(">", t)
        self.assertNotEqual(t[:20], desc[:20])
        self.assertLessEqual(len(d), 4800)

        pack = generate_seo_pack(
            streamer="Daddy Vyuk",
            game="Highlights",
            hook="But use andar se pata hai ki usne sahi kara hai aur han kahan ja rahe hain yaar bro bahut lamba hook",
        )
        self.assertLessEqual(len(pack["youtube_title"]), 95)
        self.assertTrue(pack["youtube_title"].endswith("#Shorts"))

    def test_openrouter_none_content_does_not_raise_attribute_error(self):
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {"choices": [{"message": {"content": None, "reasoning": "thinking..."}}]}
        cues = [{"start_sec": 0.0, "end_sec": 15.0, "text": "DSA vs AI 2027 brutal truth"}]
        with (
            patch("clipforge.ai.gemini_analyzer.discover_openrouter_free_models", return_value=["openrouter/free"]),
            patch("clipforge.ai.gemini_analyzer.httpx.post", return_value=fake_resp),
        ):
            res = gemini_analyzer.analyze_transcript_for_clips(
                cues=cues,
                video_title="DSA vs AI",
                streamer="Test",
                game="Tech",
                clip_count=1,
                total_duration=60.0,
                api_key="sk-or-test",
                provider="openrouter",
            )
        self.assertEqual(res["engine"], "local-fallback")
        self.assertNotIn("AttributeError", res.get("fallback_reason", ""))

    def test_openrouter_model_discovery_is_cached(self):
        gemini_analyzer._MODEL_CACHE.clear()
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {
            "data": [{"id": "meta-llama/llama-3.3-70b-instruct:free", "pricing": {"prompt": "0", "completion": "0"}}]
        }
        with patch("clipforge.ai.gemini_analyzer.httpx.get", return_value=fake_resp) as m_get:
            first = gemini_analyzer.discover_openrouter_free_models("sk-or-cache-test")
            second = gemini_analyzer.discover_openrouter_free_models("sk-or-cache-test")
        self.assertEqual(first, second)
        self.assertEqual(m_get.call_count, 1)

    def test_roman_urdu_hard_timeout_falls_back_fast_instead_of_stalling(self):
        def _slow_batch(*args, **kwargs):
            time.sleep(3.0)
            return ["late"]

        t0 = time.monotonic()
        with patch("clipforge.discovery.roman_urdu._romanize_batch_via_ai", side_effect=_slow_batch):
            out = roman_urdu._romanize_lines_via_ai(
                ["नमस्ते दोस्त"],
                api_key="sk-or-slow",
                provider="openrouter",
                max_wait_sec=0.4,
            )
        elapsed = time.monotonic() - t0
        self.assertIsNone(out)
        self.assertLess(elapsed, 1.5)

    def test_youtube_description_box_selector_cannot_match_title(self):
        from clipforge.publisher.youtube_shorts import _is_title_like_label

        self.assertTrue(_is_title_like_label("Add a title that describes your video"))
        self.assertFalse(_is_title_like_label("Tell viewers about your video (type @ to mention a channel)"))

    def test_tiktok_strict_verification_accepts_incremented_count(self):
        self.assertTrue(verify_tiktok_post_landed(27, 28, "Posts 28", "My clip", "clip_01"))
        self.assertFalse(verify_tiktok_post_landed(28, 28, "Posts 28 My clip", "My clip", "clip_01"))


if __name__ == "__main__":
    unittest.main()
