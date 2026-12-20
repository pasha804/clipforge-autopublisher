import tempfile
import unittest
from pathlib import Path

from clipforge.discovery.transcriber import chunk_cues_for_reels, write_ass_file
from clipforge.editor.overlay_gen import render_clip_overlay_png
from clipforge.editor.templates import TEMPLATES, get_template, list_templates
from clipforge.editor.preview_gen import generate_all_previews


class TestViralTemplates(unittest.TestCase):
    def test_sixteen_distinct_viral_templates_exist(self):
        items = list_templates()
        self.assertEqual(len(items), 16)
        ids = {t.id for t in items}
        expected = {
            "none",
            "split_stack",
            "hook_card",
            "neon_bubble",
            "podcast_studio",
            "breaking_news",
            "cinematic_noir",
            "cyber_gamer",
            "hormozi_kinetic",
            "apple_minimal",
            "midnight_gold",
            "street_neon",
            "calm_editorial",
            "money_emerald",
            "cinema_letterbox",
            "bold_impact_red",
        }
        self.assertEqual(ids, expected)

    def test_get_template_returns_valid_palette_and_filter_mode(self):
        t = get_template("podcast_studio")
        self.assertEqual(t.badge, "NEW")
        self.assertTrue(t.accent_hex.startswith("#"))
        self.assertIn(
            t.layout_mode,
            {
                "none",
                "split",
                "card",
                "bubble",
                "podcast",
                "news",
                "cinematic",
                "cyber",
                "kinetic",
                "minimal",
                "motivation",
                "street",
                "calm",
                "finance",
                "impact_red",
            },
        )

    def test_generate_all_previews_creates_sixteen_png_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            paths = generate_all_previews(out_dir)
            self.assertEqual(len(paths), 16)
            for p in paths:
                self.assertTrue(p.exists())
                self.assertGreater(p.stat().st_size, 1500)

    def test_render_clip_overlay_png_and_unlimited_ass_captions(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Verify all 16 designer RGBA 1080x1920 overlays generate cleanly
            for tmpl in list_templates():
                out = render_clip_overlay_png(tmpl, "PASHA_DEV · JAVA", "JAVA MEMORY EXPLAINED", Path(tmp) / f"{tmpl.id}_ov.png")
                self.assertTrue(out.exists())
                min_size = 500 if tmpl.layout_mode == "none" else 10000
                self.assertGreater(out.stat().st_size, min_size, msg=f"Overlay too small for {tmpl.id}")

            # Verify 65 cues (full 60s clip!) are NOT truncated at 42
            long_cues = [
                {"rel_start": i * 0.9, "rel_end": (i + 1) * 0.9, "text": f"Line {i} word one two"}
                for i in range(60)
            ]
            pop = chunk_cues_for_reels(long_cues, max_words=3, max_cues=None)
            self.assertGreater(len(pop), 60)
            ass_path = write_ass_file(pop, Path(tmp) / "full.ass")
            txt = ass_path.read_text(encoding="utf-8")
            self.assertIn("Dialogue:", txt)
            self.assertIn("LINE 59", txt)


if __name__ == "__main__":
    unittest.main()
