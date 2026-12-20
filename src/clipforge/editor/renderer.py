"""FFmpeg 9:16 vertical studio renderer supporting 7 viral templates, auto-scaling, captions, and loudnorm."""

from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
from typing import Iterable

from .face_tracker import detect_smart_face_crop, extract_best_thumbnail
from .facecam_locator import FacecamPreset
from .overlay_gen import BUBBLE_SIZE, BUBBLE_X, BUBBLE_Y, render_circle_mask_png, render_clip_overlay_png
from .templates import ViralTemplate, get_template


@dataclass(frozen=True)
class SubtitleCue:
    start: float
    end: float
    text: str
    color: str = "yellow"
    fontsize: int = 50
    word_timings: tuple[tuple[str, float, float], ...] = ()


def escape_drawtext(text: str) -> str:
    """Escape FFmpeg drawtext special characters cleanly."""
    cleaned = text.replace("\\", "\\\\")
    cleaned = cleaned.replace(":", "\\:")
    cleaned = cleaned.replace("'", "\\'")
    cleaned = cleaned.replace("%", "\\%")
    return cleaned


def probe_video_info(video_path: Path | str) -> dict:
    """Return width, height, and duration in seconds via ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height:format=duration",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    data = json.loads(proc.stdout)
    stream = (data.get("streams") or [{}])[0]
    fmt = data.get("format") or {}
    return {
        "width": int(stream.get("width", 1920)),
        "height": int(stream.get("height", 1080)),
        "duration": float(fmt.get("duration", 0.0)),
    }


def _to_ffmpeg_color(color_str: str) -> str:
    if color_str.startswith("#"):
        return "0x" + color_str[1:]
    return color_str


def _resolve_caption_font_spec(text: str) -> str:
    """Resolve an FFmpeg drawtext font or fontfile spec supporting Hindi/Urdu/Unicode on Windows."""
    has_non_ascii = any(ord(ch) > 127 for ch in text)
    if has_non_ascii:
        for candidate in (
            r"C:\Windows\Fonts\NirmalaB.ttf",
            r"C:\Windows\Fonts\Nirmala.ttc",
            r"C:\Windows\Fonts\Nirmala.ttf",
            r"C:\Windows\Fonts\segoeui.ttf",
        ):
            if Path(candidate).exists():
                escaped = candidate.replace("\\", "/").replace(":", "\\:")
                return f"fontfile='{escaped}'"
    return "font='Arial'"


def _subtitle_drawtext_filters(subtitles: Iterable[SubtitleCue] | None, tmpl: ViralTemplate, y_pos: int = 1380) -> list[str]:
    sub_color = _to_ffmpeg_color(tmpl.subtitle_color)
    filters: list[str] = []
    for cue in subtitles or []:
        safe_txt = escape_drawtext(cue.text)
        font_spec = _resolve_caption_font_spec(cue.text)
        fsize = max(50, int(cue.fontsize))
        filters.append(
            f"drawtext=text='{safe_txt}':{font_spec}:fontsize={fsize}:fontcolor={sub_color}:"
            f"borderw=5:bordercolor=black:shadowcolor=black@0.85:shadowx=3:shadowy=4:"
            f"box=1:boxcolor=black@0.52:boxborderw=18:"
            f"x=(w-text_w)/2:y={y_pos}:enable='between(t,{cue.start},{cue.end})'"
        )
    return filters


def build_template_filter_complex(
    template_id: str,
    header_top: str,
    header_main: str,
    footer_text: str = "",
    subtitles: Iterable[SubtitleCue] | None = None,
    preset: FacecamPreset | None = None,
    audio_lufs: int = -14,
    has_audio: bool = True,
) -> str:
    """Build a clean, borderless 1080x1920 Shorts/Reels FFmpeg filter_complex for all 7 templates."""
    tmpl = get_template(template_id)
    accent = _to_ffmpeg_color(tmpl.accent_hex)
    secondary = _to_ffmpeg_color(tmpl.secondary_hex)
    top_esc = escape_drawtext(header_top[:44])
    main_esc = escape_drawtext(header_main[:34])
    foot_esc = escape_drawtext((footer_text or "").strip()[:48])

    mode = tmpl.layout_mode
    parts: list[str] = []
    if mode == "none":
        # Pure original frame fit cleanly inside 1080x1920 with zero borders, zero headers, zero blurs!
        chain = "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black"
        sub_filters = _subtitle_drawtext_filters(subtitles, tmpl, y_pos=1560)
        if sub_filters:
            chain += "," + ",".join(sub_filters)
        chain += "[v]"
        if has_audio:
            return f"{chain};[0:a]loudnorm=I={audio_lufs}:LRA=11:TP=-1.5[a]"
        return chain

    if mode != "bubble":
        # Silky dark blurred ambient 9:16 backdrop (transparent feel, zero harsh rectangle borders)
        parts.append(
            "[0:v]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=10:2,scale=1080:1920,eq=brightness=-0.18:saturation=1.18[bg]"
        )

    if mode in {"split", "cyber"}:
        if preset:
            cam_filter = f"[0:v]{preset.facecam.to_ffmpeg_crop()},scale=1080:740:force_original_aspect_ratio=increase,crop=1080:740[cam]"
            game_filter = f"[0:v]{preset.gameplay.to_ffmpeg_crop()},scale=1080:740:force_original_aspect_ratio=increase,crop=1080:740[game]"
        else:
            cam_filter = "[0:v]crop=iw*0.38:ih*0.52:iw*0.60:ih*0.04,scale=1080:740:force_original_aspect_ratio=increase,crop=1080:740[cam]"
            game_filter = "[0:v]scale=1080:740:force_original_aspect_ratio=increase,crop=1080:740[game]"
        parts.extend(
            [
                cam_filter,
                game_filter,
                "[bg][cam]overlay=0:220[bg_cam]",
                "[bg_cam][game]overlay=0:960[base]",
            ]
        )
        sub_y = 910
    elif mode == "bubble":
        if preset:
            cam_filter = f"[0:v]{preset.facecam.to_ffmpeg_crop()},scale=300:300:force_original_aspect_ratio=increase,crop=300:300[cam]"
        else:
            cam_filter = "[0:v]crop=iw*0.28:ih*0.42:iw*0.70:ih*0.05,scale=300:300:force_original_aspect_ratio=increase,crop=300:300[cam]"
        parts.extend(
            [
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920[fullv]",
                cam_filter,
                "[fullv][cam]overlay=745:1090[base]",
            ]
        )
        sub_y = 1460
    elif mode == "news":
        # Full-width uncropped 16:9 clip centered cleanly + sleek crimson news ticker strip (no video box border)
        parts.extend(
            [
                "[0:v]scale=1080:-2:flags=lanczos[mainv]",
                "[bg][mainv]overlay=0:(H-h)/2[bg_main]",
                f"[bg_main]drawbox=x=0:y=1285:w=1080:h=68:color={accent}@0.92:t=fill,"
                "drawtext=text='BREAKING  •  HIGHLIGHT CLIP  •  WATCH TILL END':font='Arial':fontsize=28:fontcolor=white:x=(w-text_w)/2:y=1306[base]",
            ]
        )
        sub_y = 1435
    else:
        # podcast / card / cinematic: Edge-to-edge full 16:9 width (ZERO left/right crop, ZERO ugly border!)
        # Video sits cleanly centered over transparent-feel blurred 9:16 ambient backdrop
        parts.extend(
            [
                "[0:v]scale=1080:-2:flags=lanczos[mainv]",
                "[bg][mainv]overlay=0:(H-h)/2[base]",
            ]
        )
        sub_y = 1385

    # Clean borderless floating top header (soft translucent dark scrim, zero boxy outline)
    header_chain = (
        f"[base]drawbox=x=0:y=0:w=1080:h=260:color=black@0.38:t=fill,"
        f"drawtext=text='{top_esc}':font='Arial':fontsize=30:fontcolor={secondary}@0.92:borderw=3:bordercolor=black@0.85:x=(w-text_w)/2:y=92,"
        f"drawtext=text='{main_esc}':font='Arial':fontsize=48:fontcolor={accent}:borderw=4:bordercolor=black:shadowcolor=black@0.85:shadowx=2:shadowy=3:x=(w-text_w)/2:y=148"
    )

    sub_filters = _subtitle_drawtext_filters(subtitles, tmpl, y_pos=sub_y)
    video_chain = ";".join(parts) + ";" + header_chain
    if sub_filters:
        video_chain += "," + ",".join(sub_filters)

    if foot_esc:
        video_chain += (
            f",drawtext=text='{foot_esc}':font='Arial':fontsize=24:fontcolor=white@0.55:"
            f"borderw=2:bordercolor=black@0.65:x=(w-text_w)/2:y=1825[v]"
        )
    else:
        video_chain += ",null[v]"

    if has_audio:
        return f"{video_chain};[0:a]loudnorm=I={audio_lufs}:LRA=11:TP=-1.5[a]"
    return video_chain


def build_filter_complex(
    preset: FacecamPreset,
    header_top: str,
    header_main: str,
    footer_text: str = "Wait For The Ending! | Follow For Daily Viral Clips",
    subtitles: Iterable[SubtitleCue] | None = None,
    audio_lufs: int = -14,
) -> str:
    """Backward-compatible wrapper defaulting to the split_stack template."""
    return build_template_filter_complex(
        template_id="split_stack",
        header_top=header_top,
        header_main=header_main,
        footer_text=footer_text,
        subtitles=subtitles,
        preset=preset,
        audio_lufs=audio_lufs,
        has_audio=True,
    )


def _build_base_layout_parts(
    template_id: str,
    preset: FacecamPreset | None = None,
    face_crop: tuple[int, int, int, int] | None = None,
    no_facecam: bool = False,
) -> tuple[list[str], int]:
    """Build pure borderless 1080x1920 video layout + locked Medium-Bottom caption margin_v."""
    tmpl = get_template(template_id)
    mode = tmpl.layout_mode
    parts: list[str] = []

    # SMART NO-FACECAM GUARD: pure gameplay/screen recordings without a detected facecam
    # NEVER show duplicate double videos — auto-switch to Clean Full-Width Gaming Showcase!
    if no_facecam and mode in {"split", "cyber", "bubble"}:
        parts.extend(
            [
                "[0:v]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=10:2,scale=1080:1920,eq=brightness=-0.18:saturation=1.18[bg]",
                "[0:v]scale=1080:-2:flags=lanczos[mainv]",
                "[bg][mainv]overlay=0:(H-h)/2[base]",
            ]
        )
        return parts, 365

    if mode == "none":
        # Pure original frame fit cleanly inside 1080x1920 with zero borders, zero headers, zero blurs!
        parts.append("[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black[base]")
        return parts, 220

    if mode != "bubble":
        parts.append(
            "[0:v]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=10:2,scale=1080:1920,eq=brightness=-0.18:saturation=1.18[bg]"
        )

    if mode in {"split", "cyber"}:
        if preset:
            cam_filter = f"[0:v]{preset.facecam.to_ffmpeg_crop()},scale=1080:740:force_original_aspect_ratio=increase,crop=1080:740[cam]"
            game_filter = f"[0:v]{preset.gameplay.to_ffmpeg_crop()},scale=1080:740:force_original_aspect_ratio=increase,crop=1080:740[game]"
        elif face_crop:
            fw, fh, fx, fy = face_crop
            cam_filter = f"[0:v]crop={fw}:{fh}:{fx}:{fy},scale=1080:740:force_original_aspect_ratio=increase,crop=1080:740[cam]"
            game_filter = "[0:v]scale=1080:740:force_original_aspect_ratio=increase,crop=1080:740[game]"
        else:
            cam_filter = "[0:v]crop=iw*0.38:ih*0.52:iw*0.60:ih*0.04,scale=1080:740:force_original_aspect_ratio=increase,crop=1080:740[cam]"
            game_filter = "[0:v]scale=1080:740:force_original_aspect_ratio=increase,crop=1080:740[game]"
        parts.extend(
            [
                cam_filter,
                game_filter,
                "[bg][cam]overlay=0:250[bg_cam]",
                "[bg_cam][game]overlay=0:990[base]",
            ]
        )
        # Medium-bottom safe zone (never covers center gameplay!)
        margin_v = 345
    elif mode == "bubble":
        if preset:
            cam_filter = f"[0:v]{preset.facecam.to_ffmpeg_crop()},scale={BUBBLE_SIZE}:{BUBBLE_SIZE}:force_original_aspect_ratio=increase,crop={BUBBLE_SIZE}:{BUBBLE_SIZE},format=rgba[cam_sq]"
        elif face_crop:
            fw, fh, fx, fy = face_crop
            cam_filter = f"[0:v]crop={fw}:{fh}:{fx}:{fy},scale={BUBBLE_SIZE}:{BUBBLE_SIZE}:force_original_aspect_ratio=increase,crop={BUBBLE_SIZE}:{BUBBLE_SIZE},format=rgba[cam_sq]"
        else:
            cam_filter = f"[0:v]crop=iw*0.28:ih*0.42:iw*0.70:ih*0.05,scale={BUBBLE_SIZE}:{BUBBLE_SIZE}:force_original_aspect_ratio=increase,crop={BUBBLE_SIZE}:{BUBBLE_SIZE},format=rgba[cam_sq]"
        parts.extend(
            [
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920[fullv]",
                cam_filter,
                "[cam_sq][2:v]alphamerge[cam_round]",
                f"[fullv][cam_round]overlay={BUBBLE_X}:{BUBBLE_Y}[base]",
            ]
        )
        margin_v = 355
    else:
        # Full uncropped 16:9 width cleanly centered on blurred 9:16 ambient backdrop
        parts.extend(
            [
                "[0:v]scale=1080:-2:flags=lanczos[mainv]",
                "[bg][mainv]overlay=0:(H-h)/2[base]",
            ]
        )
        margin_v = 365 if mode != "news" else 340
    return parts, margin_v


def render_vertical_clip(
    input_video: Path | str,
    output_video: Path | str,
    header_top: str,
    header_main: str,
    template_id: str = "split_stack",
    preset: FacecamPreset | None = None,
    footer_text: str = "",
    subtitles: Iterable[SubtitleCue] | None = None,
    crf: int = 20,
    preset_speed: str = "superfast",
    audio_lufs: int = -14,
    bg_music_path: Path | str | None = None,
    bg_music_volume: float = 0.12,
    mute_original_audio: bool = False,
    progress_cb=None,
) -> Path:
    """Render a 1080x1920 MP4 using designer Pillow RGBA overlay (or Clean None) + word-pop captions + optional music."""
    from clipforge.discovery.transcriber import write_ass_file

    in_path = Path(input_video)
    out_path = Path(output_video)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmpl = get_template(template_id)

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(in_path)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    probe_data = json.loads(probe.stdout or "{}")
    has_audio = any(s.get("codec_type") == "audio" for s in (probe_data.get("streams") or []))
    clip_dur = max(1.0, float((probe_data.get("format") or {}).get("duration") or 30.0))

    music_file = Path(bg_music_path) if bg_music_path and str(bg_music_path).strip() and Path(bg_music_path).exists() else None
    music_vol = max(0.02, min(1.0, float(bg_music_volume or 0.12)))

    overlay_png = out_path.with_suffix(".overlay.png")
    circle_mask_png = out_path.with_suffix(".circle_mask.png")
    ass_path = out_path.with_suffix(".ass")
    sub_list = list(subtitles or [])

    try:
        smart_crop = None
        no_facecam = False
        if preset is None and tmpl.layout_mode in {"split", "cyber", "bubble"}:
            target_ar = 1.0 if tmpl.layout_mode == "bubble" else (1080 / 740)
            smart_crop = detect_smart_face_crop(in_path, target_aspect=target_ar)
            if smart_crop is None:
                no_facecam = True

        uses_circle_mask = (tmpl.layout_mode == "bubble") and (not no_facecam)
        render_clip_overlay_png(
            tmpl,
            header_top=header_top,
            header_main=header_main,
            out_png=overlay_png,
            no_facecam=no_facecam,
        )
        if uses_circle_mask:
            render_circle_mask_png(BUBBLE_SIZE, circle_mask_png)
        parts, margin_v = _build_base_layout_parts(
            template_id=template_id,
            preset=preset,
            face_crop=smart_crop,
            no_facecam=no_facecam,
        )

        if tmpl.layout_mode == "none":
            if sub_list:
                write_ass_file(sub_list, ass_path, highlight_color=tmpl.accent_hex, margin_v=margin_v)
                ass_esc = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
                parts.append(f"[base]ass='{ass_esc}'[v]")
            else:
                parts.append("[base]null[v]")
        else:
            bar_color = _to_ffmpeg_color(tmpl.secondary_hex if tmpl.layout_mode == "podcast" else tmpl.accent_hex)
            prog_bar = f"drawbox=x=0:y=1910:w='min(1080,1080*t/{clip_dur:.2f})':h=10:color={bar_color}@0.95:t=fill"
            if sub_list:
                hl_color = tmpl.secondary_hex if tmpl.layout_mode == "podcast" else tmpl.accent_hex
                write_ass_file(sub_list, ass_path, highlight_color=hl_color, margin_v=margin_v)
                ass_esc = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
                parts.append("[base][1:v]overlay=0:0[ov]")
                parts.append(f"[ov]{prog_bar},ass='{ass_esc}'[v]")
            else:
                parts.append(f"[base][1:v]overlay=0:0,{prog_bar}[v]")

        fc = ";".join(parts)

        cmd = [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-i",
            str(in_path),
            "-i",
            str(overlay_png),
        ]
        next_idx = 2
        if uses_circle_mask:
            cmd.extend(["-i", str(circle_mask_png)])
            next_idx += 1
        music_idx = None
        if music_file is not None:
            cmd.extend(["-stream_loop", "-1", "-i", str(music_file)])
            music_idx = next_idx
            next_idx += 1

        output_has_audio = False
        if music_idx is not None and (not has_audio or mute_original_audio):
            fc += f";[{music_idx}:a]atrim=0:{clip_dur:.2f},volume={music_vol:.2f},loudnorm=I={audio_lufs}:LRA=11:TP=-1.5[a]"
            output_has_audio = True
        elif music_idx is not None and has_audio:
            fc += (
                f";[0:a]loudnorm=I={audio_lufs}:LRA=11:TP=-1.5[voice]"
                f";[{music_idx}:a]atrim=0:{clip_dur:.2f},volume={music_vol:.2f}[bgm]"
                ";[voice][bgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a]"
            )
            output_has_audio = True
        elif has_audio and not mute_original_audio:
            fc += f";[0:a]loudnorm=I={audio_lufs}:LRA=11:TP=-1.5[a]"
            output_has_audio = True

        cmd.extend(["-filter_complex", fc, "-map", "[v]"])
        if output_has_audio:
            cmd.extend(["-map", "[a]", "-c:a", "aac", "-b:a", "192k"])
        cmd.extend(["-c:v", "libx264", "-preset", preset_speed, "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart"])
        if progress_cb:
            import threading as _threading
            import time as _time

            cmd.extend(["-progress", "pipe:1", "-nostats", str(out_path)])
            progress_cb(0.0, f"Starting FFmpeg 9:16 render (0% · 0/{clip_dur:.0f}s)...")
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            stderr_chunks: list[str] = []

            def _drain_stderr() -> None:
                if proc.stderr is not None:
                    try:
                        for chunk in proc.stderr:
                            stderr_chunks.append(chunk)
                            if len(stderr_chunks) > 200:
                                stderr_chunks.pop(0)
                    except Exception:
                        pass

            err_th = _threading.Thread(target=_drain_stderr, daemon=True)
            err_th.start()
            last_ts = 0.0
            cur_sec = 0.0
            cur_spd = ""
            try:
                if proc.stdout is not None:
                    for line in proc.stdout:
                        ln = line.strip()
                        if ln.startswith("out_time_us=") or ln.startswith("out_time_ms="):
                            val_str = ln.split("=", 1)[1].strip()
                            if val_str.isdigit():
                                cur_sec = max(0.0, int(val_str) / 1_000_000.0)
                        elif ln.startswith("speed="):
                            cur_spd = ln.split("=", 1)[1].strip()
                        elif ln == "progress=continue" or ln == "progress=end":
                            now = _time.time()
                            pct = max(0.0, min(100.0, (cur_sec / clip_dur) * 100.0))
                            if ln == "progress=end" or (now - last_ts) >= 0.65:
                                last_ts = now
                                spd_lbl = f" @ {cur_spd}" if cur_spd and cur_spd != "N/A" else ""
                                eta_lbl = ""
                                if cur_sec > 1.0 and cur_spd.endswith("x"):
                                    try:
                                        spd_num = float(cur_spd[:-1])
                                        if spd_num > 0.05:
                                            eta_s = max(0, int((clip_dur - cur_sec) / spd_num))
                                            eta_lbl = f" · ETA {eta_s}s"
                                    except ValueError:
                                        pass
                                progress_cb(
                                    100.0 if ln == "progress=end" else min(99.0, pct),
                                    f"Rendering 9:16 video {pct:.0f}% ({cur_sec:.0f}s / {clip_dur:.0f}s{spd_lbl}{eta_lbl})",
                                )
                rc = proc.wait()
                err_th.join(timeout=2.0)
            finally:
                if proc.stdout is not None:
                    proc.stdout.close()
                if proc.stderr is not None:
                    proc.stderr.close()
            stderr_txt = "".join(stderr_chunks)
            if rc != 0:
                raise RuntimeError(f"FFmpeg render failed: {(stderr_txt or '')[-400:]}")
            return out_path

        cmd.append(str(out_path))
        res = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg render failed: {(res.stderr or '')[-400:]}")
        return out_path
    finally:
        overlay_png.unlink(missing_ok=True)
        circle_mask_png.unlink(missing_ok=True)
        ass_path.unlink(missing_ok=True)


def extract_thumbnail(video_path: Path | str, out_jpg: Path | str, at_sec: float = 2.0) -> Path:
    """Capture the sharpest, clearest viral cover JPEG frame from a rendered MP4."""
    return extract_best_thumbnail(video_path, out_jpg, fallback_sec=at_sec)
