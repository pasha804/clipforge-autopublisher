"""FFmpeg 9:16 vertical studio renderer supporting 7 viral templates, auto-scaling, captions, and loudnorm."""

from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
from typing import Iterable

from .facecam_locator import FacecamPreset
from .templates import ViralTemplate, get_template


@dataclass(frozen=True)
class SubtitleCue:
    start: float
    end: float
    text: str
    color: str = "yellow"
    fontsize: int = 50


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


def _subtitle_drawtext_filters(subtitles: Iterable[SubtitleCue] | None, tmpl: ViralTemplate, y_pos: int = 1660) -> list[str]:
    sub_color = _to_ffmpeg_color(tmpl.subtitle_color)
    box_color = tmpl.subtitle_bg
    filters: list[str] = []
    for cue in subtitles or []:
        safe_txt = escape_drawtext(cue.text)
        font_spec = _resolve_caption_font_spec(cue.text)
        filters.append(
            f"drawtext=text='{safe_txt}':{font_spec}:fontsize={cue.fontsize}:fontcolor={sub_color}:"
            f"borderw=4:bordercolor=black:box=1:boxcolor={box_color}:boxborderw=14:"
            f"x=(w-text_w)/2:y={y_pos}:enable='between(t,{cue.start},{cue.end})'"
        )
    return filters


def build_template_filter_complex(
    template_id: str,
    header_top: str,
    header_main: str,
    footer_text: str = "Follow For Daily Viral Clips",
    subtitles: Iterable[SubtitleCue] | None = None,
    preset: FacecamPreset | None = None,
    audio_lufs: int = -14,
    has_audio: bool = True,
) -> str:
    """Build a 1080x1920 FFmpeg filter_complex graph for any of the 7 viral templates."""
    tmpl = get_template(template_id)
    accent = _to_ffmpeg_color(tmpl.accent_hex)
    secondary = _to_ffmpeg_color(tmpl.secondary_hex)
    bg_color = _to_ffmpeg_color(tmpl.bg_hex)
    top_esc = escape_drawtext(header_top[:46])
    main_esc = escape_drawtext(header_main[:34])
    foot_esc = escape_drawtext(footer_text[:54])

    mode = tmpl.layout_mode
    parts = [
        "[0:v]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=7:2,scale=1080:1920,eq=brightness=-0.12[bg]"
    ]

    if mode in {"split", "cyber"}:
        if preset:
            cam_filter = f"[0:v]{preset.facecam.to_ffmpeg_crop()},scale=720:720:force_original_aspect_ratio=increase,crop=720:720[cam]"
            game_filter = f"[0:v]{preset.gameplay.to_ffmpeg_crop()},scale=1080:730:force_original_aspect_ratio=increase,crop=1080:730[game]"
        else:
            cam_filter = "[0:v]crop=iw*0.32:ih*0.48:iw*0.66:ih*0.05,scale=720:720:force_original_aspect_ratio=increase,crop=720:720[cam]"
            game_filter = "[0:v]scale=1080:730:force_original_aspect_ratio=increase,crop=1080:730[game]"
        parts.extend(
            [
                cam_filter,
                game_filter,
                "[bg][cam]overlay=(W-w)/2:220[bg_cam]",
                f"[bg_cam]drawbox=x=(1080-728)/2:y=216:w=728:h=728:color={accent}@0.95:t=4[bg_cam_b]",
                "[bg_cam_b][game]overlay=0:965[composed]",
                f"[composed]drawbox=x=0:y=961:w=1080:h=5:color={secondary if mode == 'cyber' else accent}@0.95:t=fill[base]",
            ]
        )
        sub_y = 1715
    elif mode == "bubble":
        if preset:
            cam_filter = f"[0:v]{preset.facecam.to_ffmpeg_crop()},scale=300:300:force_original_aspect_ratio=increase,crop=300:300[cam]"
        else:
            cam_filter = "[0:v]crop=iw*0.28:ih*0.42:iw*0.70:ih*0.05,scale=300:300:force_original_aspect_ratio=increase,crop=300:300[cam]"
        parts.extend(
            [
                "[0:v]scale=1080:1150:force_original_aspect_ratio=increase,crop=1080:1150[game]",
                cam_filter,
                "[bg][game]overlay=0:310[bg_game]",
                "[bg_game][cam]overlay=740:1120[composed]",
                f"[composed]drawbox=x=737:y=1117:w=306:h=306:color={accent}@0.95:t=4[base]",
            ]
        )
        sub_y = 1520
    elif mode == "news":
        parts.extend(
            [
                "[0:v]scale=1080:940:force_original_aspect_ratio=increase,crop=1080:940[mainv]",
                "[bg][mainv]overlay=0:380[bg_main]",
                f"[bg_main]drawbox=x=0:y=375:w=1080:h=6:color={accent}:t=fill,"
                f"drawbox=x=0:y=1320:w=1080:h=72:color={accent}@0.95:t=fill,"
                "drawtext=text='LIVE UPDATE  •  VIRAL STREAM HIGHLIGHT  •  WATCH TILL END':font='Arial':fontsize=30:fontcolor=white:x=(w-text_w)/2:y=1342[base]",
            ]
        )
        sub_y = 1480
    elif mode == "cinematic":
        parts.extend(
            [
                "[0:v]scale=1080:780:force_original_aspect_ratio=increase,crop=1080:780[mainv]",
                "[bg][mainv]overlay=0:540[bg_main]",
                f"[bg_main]drawbox=x=0:y=536:w=1080:h=4:color={accent}@0.85:t=fill,"
                f"drawbox=x=0:y=1320:w=1080:h=4:color={accent}@0.85:t=fill[base]",
            ]
        )
        sub_y = 1460
    elif mode == "podcast":
        parts.extend(
            [
                "[0:v]scale=1020:1020:force_original_aspect_ratio=increase,crop=1020:1020[speaker]",
                "[bg][speaker]overlay=30:320[bg_sp]",
                f"[bg_sp]drawbox=x=26:y=316:w=1028:h=1028:color={accent}@0.92:t=5[base]",
            ]
        )
        sub_y = 1440
    else:
        parts.extend(
            [
                "[0:v]scale=1080:1040:force_original_aspect_ratio=increase,crop=1080:1040[mainv]",
                "[bg][mainv]overlay=0:360[bg_main]",
                f"[bg_main]drawbox=x=0:y=356:w=1080:h=4:color={accent}@0.9:t=fill[base]",
            ]
        )
        sub_y = 1485

    header_chain = (
        f"[base]drawbox=x=40:y=35:w=1000:h=155:color={bg_color}@0.90:t=fill,"
        f"drawbox=x=40:y=35:w=1000:h=155:color={accent}@0.90:t=3,"
        f"drawtext=text='{top_esc}':font='Arial':fontsize=34:fontcolor={secondary}:x=(w-text_w)/2:y=62,"
        f"drawtext=text='{main_esc}':font='Arial':fontsize=46:fontcolor={accent}:x=(w-text_w)/2:y=114"
    )

    sub_filters = _subtitle_drawtext_filters(subtitles, tmpl, y_pos=sub_y)
    footer_chain = (
        f"drawbox=x=90:y=1795:w=900:h=68:color={bg_color}@0.88:t=fill,"
        f"drawbox=x=90:y=1795:w=900:h=68:color={accent}@0.55:t=2,"
        f"drawtext=text='{foot_esc}':font='Arial':fontsize=27:fontcolor=white:x=(w-text_w)/2:y=1815[v]"
    )

    video_chain = ";".join(parts) + ";" + header_chain
    if sub_filters:
        video_chain += "," + ",".join(sub_filters)
    video_chain += "," + footer_chain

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


def render_vertical_clip(
    input_video: Path | str,
    output_video: Path | str,
    header_top: str,
    header_main: str,
    template_id: str = "split_stack",
    preset: FacecamPreset | None = None,
    footer_text: str = "Follow For Daily Viral Clips",
    subtitles: Iterable[SubtitleCue] | None = None,
    crf: int = 20,
    preset_speed: str = "superfast",
    audio_lufs: int = -14,
) -> Path:
    """Render a 1080x1920 MP4 with burned-in synchronized captions and faststart atom."""
    in_path = Path(input_video)
    out_path = Path(output_video)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "json", str(in_path)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    has_audio = bool(json.loads(probe.stdout or "{}").get("streams"))

    fc = build_template_filter_complex(
        template_id=template_id,
        header_top=header_top,
        header_main=header_main,
        footer_text=footer_text,
        subtitles=subtitles,
        preset=preset,
        audio_lufs=audio_lufs,
        has_audio=has_audio,
    )

    cmd = ["ffmpeg", "-nostdin", "-y", "-i", str(in_path), "-filter_complex", fc, "-map", "[v]"]
    if has_audio:
        cmd.extend(["-map", "[a]", "-c:a", "aac", "-b:a", "192k"])
    cmd.extend(["-c:v", "libx264", "-preset", preset_speed, "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path)])
    res = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg render failed: {(res.stderr or '')[-350:]}")
    return out_path


def extract_thumbnail(video_path: Path | str, out_jpg: Path | str, at_sec: float = 2.0) -> Path:
    """Capture a preview JPEG frame from a rendered MP4."""
    dest = Path(out_jpg)
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-ss", str(at_sec), "-i", str(video_path), "-vframes", "1", "-q:v", "3", str(dest)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
    )
    return dest
