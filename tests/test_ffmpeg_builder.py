import unittest

from clipforge.editor.facecam_locator import CropRegion, FacecamPreset
from clipforge.editor.renderer import (
    SubtitleCue,
    build_filter_complex,
    build_template_filter_complex,
    escape_drawtext,
)
from clipforge.editor.templates import list_templates


class TestFFmpegBuilder(unittest.TestCase):
    def test_escape_drawtext_handles_special_chars(self):
        escaped = escape_drawtext("Wait: What's 100% real?!")
        self.assertIn("\\:", escaped)
        self.assertNotIn("'", escaped.replace("\\'", ""))

    def test_build_filter_complex_generates_stack_and_subtitles(self):
        preset = FacecamPreset(
            name="test_streamer",
            facecam=CropRegion(x=2135, y=260, width=420, height=420),
            gameplay=CropRegion(x=100, y=100, width=1920, height=1300),
        )
        subs = [
            SubtitleCue(start=0.0, end=5.0, text="OH NO!", color="yellow"),
            SubtitleCue(start=5.0, end=12.0, text="RUN FAST!", color="red"),
        ]
        fc = build_filter_complex(
            preset=preset,
            header_top="STREAMER LIVE MOMENT",
            header_main="POLICE CHASE!!",
            footer_text="Follow For Daily Clips",
            subtitles=subs,
        )
        self.assertIn("crop=420:420:2135:260", fc)
        self.assertIn("crop=1920:1300:100:100", fc)
        self.assertIn("loudnorm=I=-14:LRA=11:TP=-1.5", fc)
        self.assertIn("between(t,0.0,5.0)", fc)
        self.assertIn("between(t,5.0,12.0)", fc)
        self.assertIn("[v]", fc)
        self.assertIn("[a]", fc)

    def test_all_seven_templates_generate_valid_filter_graphs(self):
        subs = [SubtitleCue(start=0.0, end=2.5, text="TESTING CAPTIONS")]
        for tmpl in list_templates():
            fc = build_template_filter_complex(
                template_id=tmpl.id,
                header_top="CREATOR STUDIO",
                header_main="VIRAL MOMENT",
                subtitles=subs,
            )
            self.assertIn("scale=1080:1920", fc)
            self.assertIn("TESTING CAPTIONS", fc)
            self.assertIn("[v]", fc)
            self.assertIn("[a]", fc)


if __name__ == "__main__":
    unittest.main()
