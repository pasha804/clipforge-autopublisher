import json
import unittest
from unittest.mock import patch

from clipforge.discovery.roman_urdu import (
    has_non_latin_indic_urdu,
    offline_transliterate_to_roman,
    romanize_cues_if_needed,
)


class _FakeResp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class TestRomanUrduCaptions(unittest.TestCase):
    def test_english_captions_remain_untouched(self):
        cues = [{"rel_start": 0.0, "rel_end": 2.0, "text": "Java has 8 primitive data types"}]
        out = romanize_cues_if_needed(cues, api_key="fake", provider="gemini")
        self.assertEqual(out[0]["text"], "Java has 8 primitive data types")

    def test_offline_transliterate_removes_all_devanagari_and_urdu(self):
        hi_txt = "अस्सलाम वालेकुम आज हम Java सीखेंगे"
        ur_txt = "سلام دوستو آج ہم پروگرامنگ سیکھیں گے"
        r_hi = offline_transliterate_to_roman(hi_txt)
        r_ur = offline_transliterate_to_roman(ur_txt)
        self.assertFalse(has_non_latin_indic_urdu(r_hi), msg=r_hi)
        self.assertFalse(has_non_latin_indic_urdu(r_ur), msg=r_ur)
        self.assertIn("Java", r_hi)

    def test_romanize_cues_uses_ai_when_available_and_keeps_english(self):
        cues = [
            {"rel_start": 0.0, "rel_end": 2.0, "text": "कुछ डेटा टाइप्स ऐसी हैं"},
            {"rel_start": 2.0, "rel_end": 4.0, "text": "Pure English sentence"},
        ]
        ai_out = json.dumps({"lines": ["Kuch data types aisi hain"]})
        with patch("clipforge.discovery.roman_urdu.discover_gemini_models", return_value=["gemini-3.5-flash-lite"]), \
             patch(
                 "clipforge.discovery.roman_urdu.httpx.post",
                 return_value=_FakeResp(200, {"candidates": [{"content": {"parts": [{"text": ai_out}]}}]}),
             ):
            res = romanize_cues_if_needed(cues, api_key="AQ.test", provider="gemini")
        self.assertEqual(res[0]["text"], "Kuch data types aisi hain")
        self.assertEqual(res[1]["text"], "Pure English sentence")
        self.assertFalse(has_non_latin_indic_urdu(res[0]["text"]))


if __name__ == "__main__":
    unittest.main()
