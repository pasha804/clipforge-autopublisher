"""Discover VOD metadata, subtitles, and download surgical segments via native Python yt_dlp."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Callable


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
    tmp_txt = root / "youtube_cookies.txt.tmp"
    try:
        tmp_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tmp_txt.replace(out_txt)
        return out_txt
    except Exception:
        try:
            tmp_txt.unlink(missing_ok=True)
        except Exception:
            pass
        return out_txt if out_txt.exists() else None


def _run_ytdlp_with_resilience(
    base_opts: dict,
    action_fn,
    sessions_dir: Path | str | None = None,
    progress_cb: Callable[[str], None] | None = None,
):
    """Run yt_dlp with fast connected-YouTube cookie auth + safe multi-client & format fallback."""
    import yt_dlp

    cookie_path = export_youtube_netscape_cookies(sessions_dir)
    attempts: list[tuple[str, dict]] = []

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
        # Auto-enable local JS runtime (Node/Deno) when installed for modern YouTube signature/n-challenge
        if "js_runtimes" not in opt:
            js_rt: dict[str, dict] = {}
            if shutil.which("deno"):
                js_rt["deno"] = {}
            if shutil.which("node"):
                js_rt["node"] = {}
            if js_rt:
                opt["js_runtimes"] = js_rt
        if use_cookies and cookie_path and cookie_path.exists():
            opt["cookiefile"] = str(cookie_path)
        return opt

    # Keep cookie-authenticated attempts first (including web_safari/mweb for age-restricted videos!)
    if cookie_path and cookie_path.exists():
        attempts.append(("default+cookies", _clone(use_cookies=True)))
        attempts.append(
            (
                "web_safari+cookies",
                _clone(
                    extra={
                        "extractor_args": {"youtube": {"player_client": ["web_safari"]}},
                        **({"format": "bv*+ba/best[ext=mp4]/best/18"} if "format" in base_opts else {}),
                    },
                    use_cookies=True,
                ),
            )
        )
        attempts.append(
            (
                "mweb+cookies",
                _clone(
                    extra={
                        "extractor_args": {"youtube": {"player_client": ["mweb"]}},
                        **({"format": "best[ext=mp4]/bv*+ba/best/18"} if "format" in base_opts else {}),
                    },
                    use_cookies=True,
                ),
            )
        )

    attempts.append(
        (
            "default+universal-format",
            _clone(
                extra={"format": "bv*+ba/best[ext=mp4]/best/18", "format_sort": ["res:720", "ext:mp4:m4a"]}
                if "format" in base_opts
                else None,
                use_cookies=False,
            ),
        )
    )

    attempts.append(
        (
            "android_vr+ios-mp4",
            _clone(
                extra={
                    "extractor_args": {"youtube": {"player_client": ["android_vr", "ios", "web"]}},
                    **({"format": "best[ext=mp4]/bv*+ba/best/18"} if "format" in base_opts else {}),
                },
                use_cookies=False,
            ),
        )
    )

    errors: list[str] = []
    last_exc: Exception | None = None
    for idx, (label, opts) in enumerate(attempts, start=1):
        try:
            if progress_cb and idx > 1:
                progress_cb(f"Retrying YouTube stream via {label} (attempt {idx}/{len(attempts)})...")
            with yt_dlp.YoutubeDL(opts) as ydl:
                return action_fn(ydl)
        except Exception as exc:
            last_exc = exc
            errors.append(str(exc))
            if progress_cb and idx < len(attempts):
                short_err = str(exc).splitlines()[-1][:90]
                progress_cb(f"Attempt {idx} failed ({short_err}); switching fallback...")
            continue

    combined = " | ".join(errors).lower()
    if "confirm your age" in combined or "inappropriate for some users" in combined:
        raise RuntimeError(
            "This YouTube video is age-restricted (18+). Please make sure your connected YouTube account in Tab 4 "
            "(Social Accounts) is age-verified, click Reset & Re-Login in Tab 4 to refresh cookies, and retry."
        ) from last_exc
    if "not a bot" in combined or "sign in to confirm you" in combined:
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
        "language": str(data.get("language") or "").lower(),
        "manual_sub_langs": list((data.get("subtitles") or {}).keys()),
        "auto_sub_langs": list((data.get("automatic_captions") or {}).keys()),
        "chapters": data.get("chapters") or [],
        "heatmap": data.get("heatmap") or [],
        "timestamp_comments": timestamp_hints[:20],
    }


def _vtt_lang_code(path: Path) -> str:
    """Extract language code from subs.<lang>.vtt (e.g. 'hi', 'ur', 'en', 'hi-orig')."""
    parts = path.name.lower().split(".")
    if len(parts) >= 3 and parts[-1] == "vtt":
        return parts[-2]
    return ""


def _prioritize_vtt_files(
    vtt_files: list[Path],
    preferred_lang: str = "",
    language_mode: str = "auto",
) -> list[Path]:
    """Sort downloaded VTT files so native Hindi/Urdu subs beat English (never alphabetical!)."""
    pref = (preferred_lang or "").strip().lower().split("-")[0]
    mode = (language_mode or "auto").strip().lower()

    def _score(p: Path) -> tuple[int, str]:
        code = _vtt_lang_code(p)
        base = code.split("-")[0]
        if mode == "english":
            if code == "en-orig":
                return (0, code)
            if base == "en":
                return (1, code)
            return (5, code)
        # Auto / Roman Urdu: ALWAYS prefer native source language (hi/ur/etc.) over translated English!
        if pref and base == pref and code.endswith("-orig"):
            return (0, code)
        if pref and base == pref:
            return (1, code)
        if mode == "roman_urdu":
            if base == "hi":
                return (2, code)
            if base == "ur":
                return (3, code)
        else:
            if base == "ur":
                return (2, code)
            if base == "hi":
                return (3, code)
        if code == "en-orig":
            return (4, code)
        if base == "en":
            return (5, code)
        return (6, code)

    return sorted(vtt_files, key=_score)


def download_subtitles(
    url: str,
    out_dir: Path | str,
    sub_langs: str = "hi,ur,en,hi-orig,ur-orig,en-orig",
    sessions_dir: Path | str | None = None,
    preferred_lang: str = "",
    language_mode: str = "auto",
    manual_sub_langs: list[str] | None = None,
) -> list[Path]:
    """Download native human/auto VTT subtitles cleanly, preferring Hindi/Urdu over translated English."""
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(dest / "subs.%(ext)s")

    pref = (preferred_lang or "").strip().lower().split("-")[0]
    mode = (language_mode or "auto").strip().lower()
    raw_langs = [s.strip().lower() for s in sub_langs.split(",") if s.strip()]

    ordered: list[str] = []
    if mode == "english":
        ordered.extend(["en-orig", "en"])
    else:
        if pref:
            ordered.extend([pref, f"{pref}-orig"])
        ordered.extend(["hi", "ur", "hi-orig", "ur-orig", "en-orig", "en"])
    for r in raw_langs:
        if r not in ordered:
            ordered.append(r)

    # Deduplicate while preserving priority order
    lang_order: list[str] = []
    seen: set[str] = set()
    for l in ordered:
        if l not in seen:
            seen.add(l)
            lang_order.append(l)

    manual_set = {str(x).lower() for x in (manual_sub_langs or [])}

    def _try_fetch(lang: str, manual_only: bool) -> list[Path]:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": not manual_only,
            "subtitleslangs": [lang],
            "subtitlesformat": "vtt",
            "ignoreerrors": True,
            "noplaylist": True,
            "outtmpl": out_tmpl,
        }
        try:
            _run_ytdlp_with_resilience(ydl_opts, lambda ydl: ydl.extract_info(url, download=True), sessions_dir=sessions_dir)
        except Exception:
            pass
        return _prioritize_vtt_files(list(dest.glob("subs*.vtt")), preferred_lang=pref, language_mode=mode)

    # Priority 1: Human/manual subtitle in highest-priority language (ZERO rate-limit, sharpest Hinglish/Urdu!)
    manual_candidates = [l for l in lang_order if (not manual_set or l in manual_set)] if manual_set else lang_order[:3]
    for lang in manual_candidates[:3]:
        found = _try_fetch(lang, manual_only=True)
        if found:
            return found

    # Priority 2: Auto-generated captions (fetch top native language first, stop on first success to avoid HTTP 429)
    for lang in lang_order[:4]:
        found = _try_fetch(lang, manual_only=False)
        if found:
            return found

    return _prioritize_vtt_files(list(dest.glob("subs*.vtt")), preferred_lang=pref, language_mode=mode)


def _make_ytdlp_progress_hook(
    progress_cb: Callable[[str], None] | None,
    progress_pct_cb: Callable[[float, str], None] | None,
):
    """Build a throttled yt_dlp progress hook reporting real-time % (0..100), MB, speed & ETA."""
    hook_state = {"last_ts": 0.0, "last_pct": -1.0}

    def _yt_hook(d: dict) -> None:
        status = d.get("status")
        now = time.time()
        if status == "downloading":
            dl_b = float(d.get("downloaded_bytes") or 0)
            tot_b = float(d.get("total_bytes") or d.get("total_bytes_estimate") or 0)
            pct_val = max(0.0, min(100.0, (dl_b / tot_b) * 100.0)) if tot_b > 0 else 0.0
            if (now - hook_state["last_ts"]) < 0.7 and abs(pct_val - hook_state["last_pct"]) < 1.0:
                return
            hook_state["last_ts"] = now
            hook_state["last_pct"] = pct_val
            spd_raw = d.get("speed")
            spd_txt = f"{spd_raw / (1024 * 1024):.1f} MB/s" if spd_raw else str(d.get("_speed_str") or "...").strip()
            eta = d.get("eta")
            eta_txt = f" · ETA {int(eta)}s" if eta and eta > 0 else ""
            dl_mb = dl_b / (1024 * 1024)
            if tot_b > 0:
                tot_mb = tot_b / (1024 * 1024)
                msg = f"Downloading {pct_val:.0f}% ({dl_mb:.1f}/{tot_mb:.1f} MB @ {spd_txt}{eta_txt})"
            else:
                msg = f"Downloading {dl_mb:.1f} MB @ {spd_txt}"
            if progress_pct_cb:
                progress_pct_cb(pct_val, msg)
            elif progress_cb:
                progress_cb(msg)
        elif status == "finished":
            if progress_pct_cb:
                progress_pct_cb(100.0, "Download finished — merging MP4 stream...")
            elif progress_cb:
                progress_cb("Download finished — merging MP4 stream...")

    return _yt_hook


def download_full_source(
    url: str,
    output_file: Path | str,
    sessions_dir: Path | str | None = None,
    progress_cb: Callable[[str], None] | None = None,
    progress_pct_cb: Callable[[float, str], None] | None = None,
) -> Path:
    """Download an entire video directly via native yt-dlp (NO FFmpeg range-seek hang, real-time %)."""
    out_path = Path(output_file)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if Path(url).exists():
        return Path(url)

    # Remove stale 0-byte or partial leftovers from prior interrupted downloads
    for stale in out_path.parent.glob(f"{out_path.stem}.*.part"):
        stale.unlink(missing_ok=True)
    if out_path.exists() and out_path.stat().st_size > 10000:
        if progress_pct_cb:
            progress_pct_cb(100.0, "Reusing already-downloaded source video...")
        return out_path
    out_path.unlink(missing_ok=True)

    import yt_dlp  # noqa: F401

    yt_hook = _make_ytdlp_progress_hook(progress_cb, progress_pct_cb)
    out_tmpl = str(out_path.with_suffix(".%(ext)s"))
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/18/best[ext=mp4]/bv*+ba/best",
        "format_sort": ["res:720", "ext:mp4:m4a"],
        "merge_output_format": "mp4",
        "concurrent_fragment_downloads": 4,
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 20,
        "progress_hooks": [yt_hook],
        "outtmpl": out_tmpl,
        "overwrites": True,
    }
    ff_loc = _resolve_ffmpeg_location()
    if ff_loc:
        ydl_opts["ffmpeg_location"] = ff_loc

    if progress_cb:
        progress_cb("Starting high-speed full video download (720p MP4)...")
    if progress_pct_cb:
        progress_pct_cb(1.0, "Connecting to YouTube stream (720p MP4)...")

    _run_ytdlp_with_resilience(ydl_opts, lambda ydl: ydl.download([url]), sessions_dir=sessions_dir, progress_cb=progress_cb)
    if out_path.exists() and out_path.stat().st_size > 10000:
        return out_path
    for cand in sorted(out_path.parent.glob(f"{out_path.stem}.*")):
        if cand.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov") and cand.stat().st_size > 10000:
            if cand.suffix.lower() == ".mp4":
                cand.replace(out_path)
                return out_path
            subprocess.run(
                ["ffmpeg", "-nostdin", "-y", "-i", str(cand), "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(out_path)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                check=True,
            )
            cand.unlink(missing_ok=True)
            return out_path
    raise RuntimeError(f"Full video download produced no MP4 file for {url}")


def download_segment(
    url: str,
    start_ts: str,
    end_ts: str,
    output_file: Path | str,
    sessions_dir: Path | str | None = None,
    progress_cb: Callable[[str], None] | None = None,
    source_duration_sec: float = 0.0,
    progress_pct_cb: Callable[[float, str], None] | None = None,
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

    # CRITICAL FIX: When downloading the FULL video (e.g. Mode 2 full_caption), NEVER use yt-dlp
    # download_ranges (which delegates to external FFmpeg range-seeking and hangs at 0 bytes!).
    is_full_video = start_sec <= 1.5 and source_duration_sec > 0 and end_sec >= (source_duration_sec - 2.5)
    if is_full_video:
        return download_full_source(
            url,
            out_path,
            sessions_dir=sessions_dir,
            progress_cb=progress_cb,
            progress_pct_cb=progress_pct_cb,
        )

    # Remove any stale target file or 0-byte .part leftover so yt_dlp writes cleanly
    if out_path.exists():
        out_path.unlink()
    for stale in out_path.parent.glob(f"{out_path.stem}.*.part"):
        stale.unlink(missing_ok=True)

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
        if progress_pct_cb:
            progress_pct_cb(50.0, f"Slicing [{start_ts} -> {end_ts}] from cached source video...")
        elif progress_cb:
            progress_cb(f"Slicing [{start_ts} -> {end_ts}] from cached source video...")
        return _slice_local_mp4(cached_full)

    yt_hook = _make_ytdlp_progress_hook(progress_cb, progress_pct_cb)

    # Use explicit stem template so yt_dlp merges cleanly into out_path
    out_tmpl = str(out_path.with_suffix(".%(ext)s"))
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/bv*+ba/best[ext=mp4]/best/18",
        "format_sort": ["res:720", "ext:mp4:m4a"],
        "merge_output_format": "mp4",
        "download_ranges": download_range_func(None, [(start_sec, end_sec)]),
        "force_keyframes_at_cuts": False,
        "concurrent_fragment_downloads": 4,
        "retries": 2,
        "fragment_retries": 2,
        "socket_timeout": 15,
        "progress_hooks": [yt_hook],
        "outtmpl": out_tmpl,
        "overwrites": True,
    }
    ff_loc = _resolve_ffmpeg_location()
    if ff_loc:
        ydl_opts["ffmpeg_location"] = ff_loc

    range_err: Exception | None = None
    try:
        if progress_cb:
            progress_cb(f"Fetching segment [{start_ts} -> {end_ts}] from YouTube...")
        _run_ytdlp_with_resilience(ydl_opts, lambda ydl: ydl.download([url]), sessions_dir=sessions_dir, progress_cb=progress_cb)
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

    # Bullet-proof fallback: download stream ONCE at <=720p (only for videos <=45 mins so long streams never stall!)
    if source_duration_sec > 0 and source_duration_sec > 2700:
        raise RuntimeError(
            f"Segment download timed out/failed on long livestream ({int(source_duration_sec/60)} mins): {range_err}"
        )

    if progress_cb:
        progress_cb("Range cut unavailable — downloading compact 720p copy once & slicing locally...")
    full_tmpl = str(cached_full.with_suffix(".%(ext)s"))
    full_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "best[height<=720][ext=mp4]/18/best[ext=mp4]/bv*+ba/best",
        "format_sort": ["res:720", "ext:mp4:m4a"],
        "merge_output_format": "mp4",
        "concurrent_fragment_downloads": 4,
        "retries": 2,
        "fragment_retries": 2,
        "socket_timeout": 15,
        "progress_hooks": [yt_hook],
        "outtmpl": full_tmpl,
        "overwrites": True,
    }
    if ff_loc:
        full_opts["ffmpeg_location"] = ff_loc
    try:
        _run_ytdlp_with_resilience(full_opts, lambda ydl: ydl.download([url]), sessions_dir=sessions_dir, progress_cb=progress_cb)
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
