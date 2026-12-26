"""Generate rich, high-CTR SEO titles, multi-paragraph descriptions, and multi-platform hashtag packs."""

from pathlib import Path
import re


_CATEGORY_TAGS: dict[str, list[str]] = {
    "gaming": ["Gaming", "GamingClips", "Gameplay", "Gamer", "Clutch", "Highlights"],
    "podcast": ["Podcast", "PodcastClips", "Mindset", "Success", "Interview", "Wisdom"],
    "tech": ["Tech", "Coding", "Programming", "AI", "SoftwareEngineering", "Developer"],
    "finance": ["Finance", "Business", "Money", "Entrepreneur", "Wealth", "Investing"],
    "news": ["BreakingNews", "Update", "TrendingNews", "Explained", "Latest", "Facts"],
    "motivation": ["Motivation", "Discipline", "SelfImprovement", "Growth", "Mindset", "Inspiration"],
    "comedy": ["Comedy", "Funny", "FunnyMoments", "Laugh", "Entertainment", "Relatable"],
}


def _slug_tag(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]", "", (text or "").strip())
    return cleaned[:24]


def generate_seo_pack(
    streamer: str,
    game: str,
    hook: str,
    extra_tags: list[str] | None = None,
    handle: str = "@creator",
    category: str = "gaming",
    reason: str = "",
) -> dict[str, str]:
    """Generate rich, multi-paragraph high-CTR SEO packages for YouTube Shorts, TikTok, and Instagram Reels."""
    clean_streamer = _slug_tag(streamer) or "Creator"
    clean_game = _slug_tag(game) or "Highlights"
    cat_key = (category or "gaming").strip().lower()
    cat_tags = _CATEGORY_TAGS.get(cat_key, _CATEGORY_TAGS["gaming"])

    base_tags: list[str] = []
    for t in [clean_streamer, clean_game, *cat_tags, "Viral", "Trending", *(extra_tags or [])]:
        tag = _slug_tag(t.lstrip("#"))
        if tag and tag.lower() not in {x.lower() for x in base_tags}:
            base_tags.append(tag)

    yt_tags = " ".join(f"#{t}" for t in [*base_tags[:10], "Shorts", "YouTubeShorts"])
    tt_tags = " ".join(f"#{t.lower()}" for t in [*base_tags[:8], "fyp", "foryou", "viral"])
    ig_tags = " ".join(f"#{t.lower()}" for t in [*base_tags[:8], "reels", "reelsviral", "explorepage"])

    hook_clean = re.sub(r"\s+", " ", (hook or "Unbelievable viral moment!")).strip()
    why_line = (reason or f"One of the most intense and high-retention highlights from {streamer}'s latest {game} session.").strip()
    suffix = " #Shorts"
    prefix = f"{streamer}: " if streamer else ""
    max_hook_len = max(20, 95 - len(prefix) - len(suffix))
    short_hook = hook_clean[:max_hook_len].rsplit(" ", 1)[0].strip() if len(hook_clean) > max_hook_len else hook_clean
    yt_title = f"{prefix}{short_hook or hook_clean[:max_hook_len]}{suffix}"[:95].strip()

    yt_desc = (
        f"🔥 {hook_clean}\n\n"
        f"{why_line} Watch all the way to the final second so you don't miss the best reaction and payoff!\n\n"
        f"📌 What's inside this Short:\n"
        f"• Creator / Channel: {streamer}\n"
        f"• Topic / Series: {game}\n"
        f"• Highlight Focus: {hook_clean}\n\n"
        f"💬 Question for you: What would YOU have done in this exact moment? Drop your reaction in the comments below!\n\n"
        f"👍 Hit LIKE if this caught you off guard and SUBSCRIBE with notifications ON for daily viral {game} Shorts & highlights.\n\n"
        f"{yt_tags}"
    )

    tt_caption = (
        f"🔥 {hook_clean}\n\n"
        f"{streamer} really just pulled this off in {game} — watch till the end! 😭👇\n"
        f"Rate this moment 1–10 in the comments & follow for daily clips.\n\n"
        f"{tt_tags}"
    )

    ig_caption = (
        f"🔥 {hook_clean}\n\n"
        f"{why_line}\n"
        f"Send this to a friend who needs to see this & follow {handle} for daily viral reels!\n\n"
        f".\n.\n{ig_tags}"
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
