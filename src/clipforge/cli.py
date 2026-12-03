"""Unified command-line interface for ClipForge AutoPublisher."""

import argparse
from pathlib import Path

from clipforge.config import ClipForgeConfig
from clipforge.discovery.stream_finder import download_segment, download_subtitles, fetch_stream_metadata
from clipforge.discovery.subtitle_peaks import find_peak_moments, parse_vtt_file
from clipforge.editor.facecam_locator import load_preset
from clipforge.editor.renderer import render_vertical_clip
from clipforge.publisher.instagram_reels import publish_instagram_reel
from clipforge.publisher.seo_pack import generate_seo_pack, write_post_pack_markdown
from clipforge.publisher.session_manager import connect_account, get_session_dir
from clipforge.publisher.tiktok import publish_tiktok
from clipforge.publisher.youtube_shorts import publish_youtube_short


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clipforge",
        description="ClipForge AutoPublisher: Stream highlight discovery, 9:16 vertical studio, and multi-platform publisher.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # connect
    p_conn = sub.add_parser("connect", help="Connect and save browser session for YouTube, TikTok, or Instagram")
    p_conn.add_argument("--platform", choices=["youtube", "tiktok", "instagram", "all"], required=True)

    # discover
    p_disc = sub.add_parser("discover", help="Scan a livestream VOD for timestamp comments and subtitle peaks")
    p_disc.add_argument("--url", required=True)
    p_disc.add_argument("--out-dir", default="output/discovery")

    # clip-render
    p_clip = sub.add_parser("render", help="Download a stream range and render a 9:16 vertical clip")
    p_clip.add_argument("--url", required=True)
    p_clip.add_argument("--start", required=True, help="Start timestamp e.g. 00:07:58")
    p_clip.add_argument("--end", required=True, help="End timestamp e.g. 00:08:55")
    p_clip.add_argument("--preset", default="ducky_1440p")
    p_clip.add_argument("--header-top", required=True)
    p_clip.add_argument("--header-main", required=True)
    p_clip.add_argument("--out-video", required=True)

    # publish
    p_pub = sub.add_parser("publish", help="Publish a rendered 9:16 video to YouTube Shorts, TikTok, or Instagram")
    p_pub.add_argument("--video", required=True)
    p_pub.add_argument("--streamer", required=True)
    p_pub.add_argument("--game", required=True)
    p_pub.add_argument("--hook", required=True)
    p_pub.add_argument("--platform", choices=["youtube", "tiktok", "instagram", "all"], default="all")
    p_pub.add_argument("--headless", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = ClipForgeConfig.from_env()

    if args.command == "connect":
        targets = ["youtube", "tiktok", "instagram"] if args.platform == "all" else [args.platform]
        for plat in targets:
            connect_account(cfg.sessions_dir, plat)
        return 0

    if args.command == "discover":
        meta = fetch_stream_metadata(args.url)
        vtts = download_subtitles(args.url, args.out_dir)
        print(f"Title: {meta['title']} | Duration: {meta['duration']}s")
        for hint in meta["timestamp_comments"][:5]:
            print(f"  [{hint['likes']} likes] {hint['timestamps']} -> {hint['text'][:90]}")
        if vtts:
            cues = parse_vtt_file(vtts[0])
            peaks = find_peak_moments(cues)[:10]
            print(f"Top subtitle peaks ({vtts[0].name}):")
            for p in peaks:
                print(f"  [{p['start']}] score={p['score']} | {p['text']}")
        return 0

    if args.command == "render":
        raw_path = cfg.output_dir / "raw" / "segment.mp4"
        download_segment(args.url, args.start, args.end, raw_path)
        preset = load_preset(args.preset)
        render_vertical_clip(
            input_video=raw_path,
            output_video=args.out_video,
            preset=preset,
            header_top=args.header_top,
            header_main=args.header_main,
            crf=cfg.default_crf,
            audio_lufs=cfg.audio_lufs,
        )
        print(f"Rendered: {args.out_video}")
        return 0

    if args.command == "publish":
        pack = generate_seo_pack(streamer=args.streamer, game=args.game, hook=args.hook)
        write_post_pack_markdown(pack, args.video, Path(args.video).with_suffix(".POST_PACK.md"))
        targets = ["youtube", "tiktok", "instagram"] if args.platform == "all" else [args.platform]
        for plat in targets:
            sess = get_session_dir(cfg.sessions_dir, plat)
            if plat == "youtube":
                publish_youtube_short(args.video, pack["youtube_title"], pack["youtube_description"], sess, headless=args.headless)
            elif plat == "tiktok":
                publish_tiktok(args.video, pack["tiktok_caption"], sess, headless=args.headless)
            elif plat == "instagram":
                publish_instagram_reel(args.video, pack["instagram_caption"], sess, headless=args.headless)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
