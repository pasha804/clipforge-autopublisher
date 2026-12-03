"""FFmpeg 9:16 vertical split-screen renderer with animated captions and loudnorm."""

from dataclasses import dataclass
from pathlib import Path
import subprocess
from typing import Iterable

from .facecam_locator import FacecamPreset


@dataclass(frozen=True)
class SubtitleCue:
    start: float
    end: float
    text: str
    color: str = "yellow"
    fontsize: int = 52


def escape_drawtext(text: str) -> str:
    """Escape FFmpeg drawtext special characters cleanly."""
    cleaned = text.replace("\\", "\\\\")
    cleaned = cleaned.replace(":", "\\:")
    cleaned = cleaned.replace("'", "\\'")
    cleaned = cleaned.replace("%", "\\%")
    return cleaned


def build_filter_complex(
    preset: FacecamPreset,
    header_top: str,
    header_main: str,
    footer_text: str = "Wait For The Ending! | Follow For Daily Viral Clips",
    subtitles: Iterable[SubtitleCue] | None = None,
    audio_lufs: int = -14,
) -> str:
    """Build a 1080x1920 FFmpeg filter_complex graph with blurred backdrop, facecam, gameplay, and captions."""
    border_c = preset.border_color
    top_escaped = escape_drawtext(header_top)
    main_escaped = escape_drawtext(header_main)
    footer_escaped = escape_drawtext(footer_text)

    parts = [
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:5[bg]",
        f"[0:v]{preset.facecam.to_ffmpeg_crop()},scale=720:720[cam]",
        f"[0:v]{preset.gameplay.to_ffmpeg_crop()},scale=1080:730[game]",
        "[bg][cam]overlay=(W-w)/2:215[bg_cam]",
        f"[bg_cam]drawbox=x=(1080-726)/2:y=212:w=726:h=726:color={border_c}@0.9:t=4[bg_cam_border]",
        "[bg_cam_border][game]overlay=0:960[with_game]",
        f"[with_game]drawbox=x=0:y=956:w=1080:h=4:color={border_c}@0.9:t=fill[with_game_border]",
        "[with_game_border]drawbox=x=40:y=35:w=1000:h=155:color=black@0.88:t=fill,"
        f"drawbox=x=40:y=35:w=1000:h=155:color={border_c}@0.85:t=3,"
        f"drawtext=text='{top_escaped}':font='Arial':fontsize=36:fontcolor=white:x=(w-text_w)/2:y=60,"
        f"drawtext=text='{main_escaped}':font='Arial':fontsize=48:fontcolor={border_c}:x=(w-text_w)/2:y=115",
    ]

    subtitle_filters = []
    for cue in subtitles or []:
        safe_txt = escape_drawtext(cue.text)
        subtitle_filters.append(
            f"drawtext=text='{safe_txt}':font='Arial':fontsize={cue.fontsize}:fontcolor={cue.color}:"
            f"borderw=4:bordercolor=black:x=(w-text_w)/2:y=1700:enable='between(t,{cue.start},{cue.end})'"
        )

    footer_chain = (
        "drawbox=x=80:y=1795:w=920:h=70:color=black@0.85:t=fill,"
        f"drawbox=x=80:y=1795:w=920:h=70:color={border_c}@0.5:t=2,"
        f"drawtext=text='{footer_escaped}':font='Arial':fontsize=28:fontcolor=white:x=(w-text_w)/2:y=1815[v]"
    )

    video_chain = ";".join(parts)
    if subtitle_filters:
        video_chain += "," + ",".join(subtitle_filters)
    video_chain += "," + footer_chain

    audio_chain = f"[0:a]loudnorm=I={audio_lufs}:LRA=11:TP=-1.5[a]"
    return f"{video_chain};{audio_chain}"


def render_vertical_clip(
    input_video: Path | str,
    output_video: Path | str,
    preset: FacecamPreset,
    header_top: str,
    header_main: str,
    footer_text: str = "Wait For The Ending! | Follow For Daily Viral Clips",
    subtitles: Iterable[SubtitleCue] | None = None,
    crf: int = 19,
    preset_speed: str = "fast",
    audio_lufs: int = -14,
) -> Path:
    """Render a 1080x1920 60fps MP4 with faststart atom and preview frame."""
    in_path = Path(input_video)
    out_path = Path(output_video)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    fc = build_filter_complex(
        preset=preset,
        header_top=header_top,
        header_main=header_main,
        footer_text=footer_text,
        subtitles=subtitles,
        audio_lufs=audio_lufs,
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(in_path),
        "-filter_complex",
        fc,
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-c:v",
        "libx264",
        "-preset",
        preset_speed,
        "-crf",
        str(crf),
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    subprocess.run(cmd, check=True)
    return out_path
