import unittest
from pathlib import Path
import tempfile

from clipforge.discovery.subtitle_peaks import parse_vtt_content, find_peak_moments


SAMPLE_VTT = """WEBVTT
Kind: captions
Language: en

00:00:10.000 --> 00:00:13.500
Welcome back to the stream guys

00:08:03.510 --> 00:08:07.990
<c>Police</c> aagayi! Bhago bhago bhago!

00:08:08.000 --> 00:08:12.500
Taxi pe baitho jaldi!!

00:08:09.000 --> 00:08:11.000
Bhago jaldi!

00:15:20.000 --> 00:15:24.000
We are rich as hell! Oh cash cash cash!
"""


class TestVTTParser(unittest.TestCase):
    def test_parse_vtt_strips_html_and_extracts_cues(self):
        cues = parse_vtt_content(SAMPLE_VTT)
        self.assertEqual(len(cues), 5)
        self.assertEqual(cues[1]["start"], "00:08:03.510")
        self.assertNotIn("<c>", cues[1]["text"])
        self.assertIn("Police", cues[1]["text"])

    def test_find_peak_moments_deduplicates_time_windows(self):
        cues = parse_vtt_content(SAMPLE_VTT)
        peaks = find_peak_moments(
            cues,
            keywords=["police", "bhago", "rich", "cash"],
            dedup_window_seconds=60,
        )
        # 00:08:03 and 00:08:08 are within 60s -> grouped into 1 peak; 00:15:20 -> 2nd peak
        self.assertEqual(len(peaks), 2)
        self.assertEqual(peaks[0]["start"], "00:08:03.510")
        self.assertEqual(peaks[1]["start"], "00:15:20.000")
        self.assertGreaterEqual(peaks[0]["score"], 2)


if __name__ == "__main__":
    unittest.main()
