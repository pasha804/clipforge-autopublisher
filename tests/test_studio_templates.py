import tempfile
import unittest
from pathlib import Path

from clipforge.editor.templates import TEMPLATES, get_template, list_templates
from clipforge.editor.preview_gen import generate_all_previews


class TestViralTemplates(unittest.TestCase):
    def test_seven_distinct_viral_templates_exist(self):
        items = list_templates()
        self.assertEqual(len(items), 7)
        ids = {t.id for t in items}
        expected = {
            "split_stack",
            "hook_card",
            "neon_bubble",
            "podcast_studio",
            "breaking_news",
            "cinematic_noir",
            "cyber_gamer",
        }
        self.assertEqual(ids, expected)

    def test_get_template_returns_valid_palette_and_filter_mode(self):
        t = get_template("podcast_studio")
        self.assertEqual(t.badge, "NEW")
        self.assertTrue(t.accent_hex.startswith("#"))
        self.assertIn(t.layout_mode, {"split", "card", "bubble", "podcast", "news", "cinematic", "cyber"})

    def test_generate_all_previews_creates_seven_png_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            paths = generate_all_previews(out_dir)
            self.assertEqual(len(paths), 7)
            for p in paths:
                self.assertTrue(p.exists())
                self.assertGreater(p.stat().st_size, 1500)


if __name__ == "__main__":
    unittest.main()
