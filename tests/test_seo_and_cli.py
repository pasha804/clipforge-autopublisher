import tempfile
import unittest
from pathlib import Path

from clipforge.cli import build_parser
from clipforge.publisher.seo_pack import generate_seo_pack, write_post_pack_markdown


class TestSeoAndCli(unittest.TestCase):
    def test_generate_seo_pack_bounds_youtube_title_to_100_chars(self):
        long_hook = "This is an extraordinarily long viral hook description designed to test YouTube title length limits safely!"
        pack = generate_seo_pack(streamer="Ducky Bhai", game="GTA 6", hook=long_hook)
        self.assertLessEqual(len(pack["youtube_title"]), 100)
        self.assertIn("#DuckyBhai", pack["youtube_description"])
        self.assertIn("#fyp", pack["tiktok_caption"])
        self.assertIn("#reelsviral", pack["instagram_caption"])

    def test_write_post_pack_markdown_creates_file(self):
        pack = generate_seo_pack(streamer="Ducky Bhai", game="GTA 6", hook="Police chase chaos!")
        with tempfile.TemporaryDirectory() as tmp:
            out_md = Path(tmp) / "POST_PACK.md"
            write_post_pack_markdown(pack, "clip.mp4", out_md)
            text = out_md.read_text(encoding="utf-8")
            self.assertIn("YouTube Shorts", text)
            self.assertIn("TikTok", text)
            self.assertIn("Instagram Reels", text)

    def test_cli_parser_parses_publish_command(self):
        parser = build_parser()
        args = parser.parse_args(
            [
                "publish",
                "--video",
                "clip.mp4",
                "--streamer",
                "Ducky Bhai",
                "--game",
                "GTA 6",
                "--hook",
                "Taxi escape!",
                "--platform",
                "youtube",
            ]
        )
        self.assertEqual(args.command, "publish")
        self.assertEqual(args.platform, "youtube")


if __name__ == "__main__":
    unittest.main()
