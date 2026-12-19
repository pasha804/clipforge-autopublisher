"""Discover VOD metadata, subtitles, and download surgical segments via native Python yt_dlp."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


TIMESTAMP_COMMENT_RE = re.compile(r"(\d{1,2}:\d{2}(?::\d{2})?)")


def export_youtube_netscape_cookies(sessions_dir: Path | str | None) -> Path | None:
    """Convert connected YouTube Playwright/Patchright state JSON into a Netscape cookies.txt for yt_dlp."""
    if not sessions_dir:
        return None
    root = Path(sessions_dir)
    state_file = root / "youtube_state.json"
    if not state_file.exists():
        return None
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        cookies = data.get("cookies") or []
    except Exception:
        return None

    lines = ["# Netscape HTTP Cookie File", "# Auto-exported by ClipForge Studio for authenticated yt-dlp access"]
    count = 0
    for c in cookies:
        dom = str(c.get("domain") or "").strip()
        if not dom or not any(h in dom.lower() for h in ("youtube.com", "google.com")):
            continue
        name = str(c.get("name") or "").strip()
        val = str(c.get("value") or "")
        if not name:
            continue
        include_sub = "TRUE" if dom.startswith(".") else "FALSE"
        path = str(c.get("path") or "/")
        secure = "TRUE" if c.get("secure") else "FALSE"
        try:
            exp = int(float(c.get("expires", 0) or 0))
            if exp < 0:
                exp = 0
        except Exception:
            exp = 0
        lines.append(f"{dom}\t{include_sub}\t{path}\t{secure}\t{exp}\t{name}\t{val}")
        count += 1

    if count == 0:
        return None
    out_txt = root / "youtube_cookies.txt"
    try:
        out_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return out_txt
    except Exception:
        return None


def _run_ytdlp_with_resilience(base_opts: dict, action_fn, sessions_dir: Path | str | None = None):
    """Run yt_dlp with automatic connected-YouTube cookie auth + safe multi-client & format fallback."""
    import yt_dlp

    cookie_path = export_youtube_netscape_cookies(sessions_dir)
    attempts: list[dict] = []

    def _clone(extra: dict | None = None, use_cookies: bool = False) -> dict:
        opt = dict(base_opts)
        if extra:
            for k, v in extra.items():
                if k == "extractor_args":
                    ea = dict(opt.get("extractor_args") or {})
                    for ek, ev in v.items():
                        cur = dict(ea.get(ek) or {})
                        cur.update(ev)
                        ea[ek] = cur
                    opt["extractor_args"] = ea
                else:
                    opt[k] = v
        if use_cookies and cookie_path and cookie_path.exists():
            opt["cookiefile"] = str(cookie_path)
        return opt

    # 1. Default client (best HLS + HTTPS quality) with cookies if connected
    if cookie_path and cookie_path.exists():
        attempts.append(_clone(use_cookies=True))

    # 2. Default client without cookies (avoids stale/restricted cookie format mismatch)
    attempts.append(_clone(use_cookies=False))

    # 3. Safe progressive/universal format ladder on default client (handles videos lacking MP4+M4A DASH pairs)
    if "format" in base_opts:
        attempts.append(
            _clone(
                extra={"format": "bv*+ba/best[ext=mp4]/best/18", "format_sort": ["res:1080", "ext:mp4:m4a"]},
                use_cookies=False,
            )
        )

    # 4. Android VR + iOS + Web client fallback (far more reliable than deprecated tv_embedded!)
    attempts.append(
        _clone(
            extra={
                "extractor_args": {"youtube": {"player_client": ["android_vr", "ios", "web"]}},
                **({"format": "bv*+ba/best[ext=mp4]/best/18"} if "format" in base_opts else {}),
            },
            use_cookies=False,
        )
    )
    if cookie_path and cookie_path.exists():
        attempts.append(
            _clone(
                extra={
                    "extractor_args": {"youtube": {"player_client": ["android_vr", "ios", "web"]}},
                    **({"format": "bv*+ba/best[ext=mp4]/best/18"} if "format" in base_opts else {}),
                },
                use_cookies=True,
            )
        )

    errors: list[str] = []
    last_exc: Exception | None = None
    for opts in attempts:
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                return action_fn(ydl)
        except Exception as exc:
            last_exc = exc
            errors.append(str(exc))
            continue

    combined = " | ".join(errors).lower()
    if "not a bot" in combined or "sign in to confirm" in combined:
        raise RuntimeError(
            "YouTube asked to confirm you're not a bot. Please make sure your YouTube account is connected "
            "in Tab 4 (Social Accounts) — ClipForge will automatically reuse your signed-in YouTube cookies — "
            "or click Reset & Re-Login in Tab 4 and retry."
        ) from last_exc
    if "format is not available" in combined:
        raise RuntimeError(
            "YouTube temporarily restricted this video's stream formats (Requested format is not available). "
            "Wait a few seconds, ensure YouTube is connected in Tab 4, or try another video link."
        ) from last_exc
    raise RuntimeError(errors[0] if errors else "Unknown yt-dlp error") from last_exc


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


def fetch_stream_metadata(url: str, max_comments: int = 40, sessions_dir: Path | str | None = None) -> dict:
    """Fetch YouTube/VOD metadata, chapters, heatmap, and timestamp hints using native yt_dlp."""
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

    data = _run_ytdlp_with_resilience(ydl_opts, lambda ydl: ydl.extract_info(url, download=False), sessions_dir=sessions_dir)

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


def download_subtitles(
    url: str,
    out_dir: Path | str,
    sub_langs: str = "en,hi,ur,hi-orig",
    sessions_dir: Path | str | None = None,
) -> list[Path]:
    """Download auto-generated VTT subtitles cleanly, returning [] gracefully on HTTP 429 or missing subs."""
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
        _run_ytdlp_with_resilience(ydl_opts, lambda ydl: ydl.extract_info(url, download=True), sessions_dir=sessions_dir)
    except Exception:
        # Gracefully fall back to offline Whisper per-clip transcription when YouTube rate-limits VTTs
        pass
    return sorted(dest.glob("subs*.vtt"))


def download_segment(
    url: str,
    start_ts: str,
    end_ts: str,
    output_file: Path | str,
    sessions_dir: Path | str | None = None,
) -> Path:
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

    def _slice_local_mp4(src_file: Path) -> Path:
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-ss",
            str(start_ts),
            "-to",
            str(end_ts),
            "-i",
            str(src_file),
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
        if res.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"FFmpeg slice failed: {(res.stderr or '')[-300:]}")
        return out_path

    # Reuse cached full source video if an earlier segment triggered full-source fallback
    cached_full = out_path.parent / "_source_cache.mp4"
    if cached_full.exists() and cached_full.stat().st_size > 10000:
        return _slice_local_mp4(cached_full)

    # Use explicit stem template so yt_dlp merges cleanly into out_path
    out_tmpl = str(out_path.with_suffix(".%(ext)s"))
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/bv*+ba/best[ext=mp4]/best/18",
        "format_sort": ["res:1080", "ext:mp4:m4a"],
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

    range_err: Exception | None = None
    try:
        _run_ytdlp_with_resilience(ydl_opts, lambda ydl: ydl.download([url]), sessions_dir=sessions_dir)
    except Exception as exc:
        range_err = exc

    if out_path.exists() and out_path.stat().st_size > 1000:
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

    # Bullet-proof fallback: download stream ONCE without download_ranges & slice locally with FFmpeg!
    full_tmpl = str(cached_full.with_suffix(".%(ext)s"))
    full_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "best[ext=mp4]/bv*+ba/best/18",
        "format_sort": ["res:720", "ext:mp4:m4a"],
        "merge_output_format": "mp4",
        "concurrent_fragment_downloads": 6,
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 25,
        "outtmpl": full_tmpl,
        "overwrites": True,
    }
    if ff_loc:
        full_opts["ffmpeg_location"] = ff_loc
    try:
        _run_ytdlp_with_resilience(full_opts, lambda ydl: ydl.download([url]), sessions_dir=sessions_dir)
        for cand in sorted(out_path.parent.glob("_source_cache.*")):
            if cand.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov") and cand.stat().st_size > 10000:
                if cand != cached_full:
                    cand.replace(cached_full)
                return _slice_local_mp4(cached_full)
    except Exception as full_exc:
        if range_err:
            raise RuntimeError(str(range_err)) from full_exc
        raise

    if range_err:
        raise RuntimeError(str(range_err)) from range_err
    raise RuntimeError(f"Failed to download video segment [{start_ts}-{end_ts}] from {url}")
