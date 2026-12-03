"""Generate SEO titles, descriptions, and multi-platform hashtag packs."""

from pathlib import Path


def generate_seo_pack(
    streamer: str,
    game: str,
    hook: str,
    extra_tags: list[str] | None = None,
    handle: str = "@thebestinuniverse",
) -> dict[str, str]:
    """Generate optimized metadata dictionaries for YouTube Shorts, TikTok, and Instagram Reels."""
    clean_streamer = streamer.replace(" ", "")
    clean_game = game.replace(" ", "")
    base_tags = [clean_streamer, clean_game, "Gaming", "FunnyMoments", "Viral", "Trending"]
    if extra_tags:
        base_tags.extend(t.lstrip("#") for t in extra_tags)

    yt_tags = " ".join(f"#{t}" for t in [*base_tags, "Shorts", "YouTubeShorts"])
    tt_tags = " ".join(f"#{t.lower()}" for t in [*base_tags, "fyp", "foryou"])
    ig_tags = " ".join(f"#{t.lower()}" for t in [*base_tags, "reelsviral", "explorepage"])

    yt_title = f"{streamer}: {hook} #Shorts #{clean_streamer}"[:100]
    yt_desc = (
        f"{hook}\n\n"
        f"Streamer: {streamer}\n"
        f"Game: {game}\n\n"
        f"Drop a LIKE if you enjoyed the clip and subscribe for daily highlights!\n\n"
        f"{yt_tags}"
    )
    tt_caption = f"{streamer} in {game} — {hook} {tt_tags}"
    ig_caption = (
        f"{hook}\n\n"
        f"Follow {handle} for daily viral gaming moments!\n\n.\n.\n{ig_tags}"
    )
    return {
        "youtube_title": yt_title,
        "youtube_description": yt_desc,
        "tiktok_caption": tt_caption,
        "instagram_caption": ig_caption,
    }


def write_post_pack_markdown(pack: dict[str, str], video_path: Path | str, out_file: Path | str) -> Path:
    """Persist a ready-to-paste POST_PACK.md file alongside a rendered clip."""
    dest = Path(out_file)
    dest.parent.mkdir(parents=True, exist_ok=True)
    md = (
        f"# Posting & SEO Pack\n\n"
        f"**Video File:** `{Path(video_path).name}`\n\n"
        f"## YouTube Shorts\n"
        f"- **Title:** `{pack['youtube_title']}`\n\n"
        f"```text\n{pack['youtube_description']}\n```\n\n"
        f"## TikTok\n```text\n{pack['tiktok_caption']}\n```\n\n"
        f"## Instagram Reels\n```text\n{pack['instagram_caption']}\n```\n"
    )
    dest.write_text(md, encoding="utf-8")
    return dest
