"""Discover VOD metadata, subtitles, and download surgical segments via yt-dlp."""

import json
from pathlib import Path
import re
import subprocess


TIMESTAMP_COMMENT_RE = re.compile(r"(\d{1,2}:\d{2}(?::\d{2})?)")


def fetch_stream_metadata(url: str, max_comments: int = 80) -> dict:
    """Fetch stream metadata and top viewer timestamp comments without downloading video."""
    cmd = [
        "yt-dlp",
        "--dump-single-json",
        "--skip-download",
        "--write-comments",
        "--extractor-args",
        f"youtube:max_comments={max_comments},all,{max_comments},0",
        url,
    ]
    proc = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    data = json.loads(proc.stdout)

    timestamp_hints = []
    for comment in data.get("comments") or []:
        text = comment.get("text", "")
        matches = TIMESTAMP_COMMENT_RE.findall(text)
        if matches:
            timestamp_hints.append(
                {
                    "author": comment.get("author"),
                    "likes": comment.get("like_count", 0),
                    "timestamps": matches,
                    "text": text,
                }
            )
    timestamp_hints.sort(key=lambda c: c["likes"], reverse=True)

    return {
        "title": data.get("title"),
        "channel": data.get("channel"),
        "duration": data.get("duration"),
        "chapters": data.get("chapters") or [],
        "heatmap": data.get("heatmap") or [],
        "timestamp_comments": timestamp_hints[:20],
    }


def download_subtitles(url: str, out_dir: Path | str, sub_langs: str = "en,hi-orig") -> list[Path]:
    """Download auto-generated VTT subtitles for peak scanning."""
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(dest / "subs.%(ext)s")
    cmd = [
        "yt-dlp",
        "--write-auto-subs",
        "--sub-lang",
        sub_langs,
        "--sub-format",
        "vtt",
        "--skip-download",
        "-o",
        out_tmpl,
        url,
    ]
    subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8")
    return sorted(dest.glob("subs*.vtt"))


def download_segment(url: str, start_ts: str, end_ts: str, output_file: Path | str) -> Path:
    """Download only the exact [start_ts, end_ts] range from a long stream or slice local file."""
    out_path = Path(output_file)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if Path(url).exists():
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-ss",
            str(start_ts),
            "-to",
            str(end_ts),
            "-i",
            str(url),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            str(out_path),
        ]
        subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
        return out_path

    section_spec = f"*{start_ts}-{end_ts}"
    cmd = [
        "yt-dlp",
        "--download-sections",
        section_spec,
        "-f",
        "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "-o",
        str(out_path),
        url,
    ]
    subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
    return out_path
