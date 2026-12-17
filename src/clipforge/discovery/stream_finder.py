"""Discover VOD metadata, subtitles, and download surgical segments via native Python yt_dlp."""

from pathlib import Path
import re
import shutil
import subprocess
import sys


TIMESTAMP_COMMENT_RE = re.compile(r"(\d{1,2}:\d{2}(?::\d{2})?)")


def _hms_to_seconds(ts: str | float | int) -> float:
    if isinstance(ts, (int, float)):
        return float(ts)
    parts = [float(p) for p in str(ts).strip().split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] if parts else 0.0


def _resolve_ffmpeg_location() -> str | None:
    """Locate bundled bin/ffmpeg.exe inside PyInstaller EXE or system PATH."""
    if getattr(sys, "frozen", False):
        candidate = Path(sys.executable).resolve().parent / "bin" / "ffmpeg.exe"
        if candidate.exists():
            return str(candidate.parent)
    found = shutil.which("ffmpeg")
    return str(Path(found).parent) if found else None


def fetch_stream_metadata(url: str, max_comments: int = 40) -> dict:
    """Fetch YouTube/VOD metadata, chapters, heatmap, and timestamp hints using native yt_dlp."""
    import yt_dlp

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
        "ignoreerrors": False,
        "noplaylist": True,
    }
    if _resolve_ffmpeg_location():
        ydl_opts["ffmpeg_location"] = _resolve_ffmpeg_location()

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        data = ydl.extract_info(url, download=False)

    if not isinstance(data, dict):
        raise RuntimeError(f"Could not read video metadata for URL: {url}")

    timestamp_hints = []
    desc = str(data.get("description") or "")
    for line in desc.splitlines():
        matches = TIMESTAMP_COMMENT_RE.findall(line)
        if matches:
            timestamp_hints.append(
                {
                    "author": data.get("channel") or "Description",
                    "likes": 100,
                    "timestamps": matches,
                    "text": line.strip(),
                }
            )

    for comment in (data.get("comments") or [])[:max_comments]:
        text = str(comment.get("text") or "")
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
        "channel": data.get("channel") or data.get("uploader"),
        "duration": data.get("duration"),
        "chapters": data.get("chapters") or [],
        "heatmap": data.get("heatmap") or [],
        "timestamp_comments": timestamp_hints[:20],
    }


def download_subtitles(url: str, out_dir: Path | str, sub_langs: str = "en,hi,ur,hi-orig") -> list[Path]:
    """Download auto-generated VTT subtitles cleanly, returning [] gracefully on HTTP 429 or missing subs."""
    import yt_dlp

    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    langs = [s.strip() for s in sub_langs.split(",") if s.strip()]
    out_tmpl = str(dest / "subs.%(ext)s")

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": langs[:2],  # Request top 2 langs to avoid YouTube 429 subtitle rate limits
        "subtitlesformat": "vtt",
        "ignoreerrors": True,
        "noplaylist": True,
        "outtmpl": out_tmpl,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.extract_info(url, download=True)
    except Exception:
        # Gracefully fall back to offline Whisper per-clip transcription when YouTube rate-limits VTTs
        pass
    return sorted(dest.glob("subs*.vtt"))


def download_segment(url: str, start_ts: str, end_ts: str, output_file: Path | str) -> Path:
    """Download only the exact [start_ts, end_ts] range from a YouTube URL or slice a local MP4."""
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
        res = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg slice failed: {(res.stderr or '')[-300:]}")
        return out_path

    import yt_dlp
    from yt_dlp.utils import download_range_func

    start_sec = _hms_to_seconds(start_ts)
    end_sec = max(start_sec + 5.0, _hms_to_seconds(end_ts))

    # Remove any stale target file so yt_dlp writes cleanly
    if out_path.exists():
        out_path.unlink()

    # Use explicit stem template so yt_dlp merges cleanly into out_path
    out_tmpl = str(out_path.with_suffix(".%(ext)s"))
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best[ext=mp4]/best",
        "merge_output_format": "mp4",
        "download_ranges": download_range_func(None, [(start_sec, end_sec)]),
        "force_keyframes_at_cuts": True,
        "concurrent_fragment_downloads": 6,
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 20,
        "outtmpl": out_tmpl,
        "overwrites": True,
    }
    ff_loc = _resolve_ffmpeg_location()
    if ff_loc:
        ydl_opts["ffmpeg_location"] = ff_loc

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])

    if out_path.exists():
        return out_path
    # Check if yt_dlp produced another container extension (e.g. .mkv/.webm) and remux/rename
    candidates = sorted(out_path.parent.glob(f"{out_path.stem}.*"))
    for cand in candidates:
        if cand.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov") and cand.stat().st_size > 1000:
            if cand.suffix.lower() == ".mp4":
                cand.replace(out_path)
                return out_path
            subprocess.run(
                ["ffmpeg", "-nostdin", "-y", "-i", str(cand), "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(out_path)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=True,
            )
            cand.unlink(missing_ok=True)
            return out_path
    raise RuntimeError(f"Failed to download video segment [{start_ts}-{end_ts}] from {url}")
