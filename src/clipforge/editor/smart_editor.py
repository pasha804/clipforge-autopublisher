"""Smart silence jump-cut trimmer & caption timestamp remapper (FFmpeg-Skill + Video-Use MIT patterns)."""

from pathlib import Path
import re
import subprocess


_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)")


def detect_silence_intervals(
    video_path: Path | str,
    noise_db: float = -32.0,
    min_silence: float = 0.75,
) -> list[tuple[float, float]]:
    """Run FFmpeg silencedetect to find dead-air spans (start, end) in seconds."""
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-i",
        str(video_path),
        "-af",
        f"silencedetect=noise={noise_db}dB:d={min_silence}",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    stderr = res.stderr or ""
    intervals: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in stderr.splitlines():
        ms = _SILENCE_START_RE.search(line)
        if ms:
            cur_start = float(ms.group(1))
            continue
        me = _SILENCE_END_RE.search(line)
        if me and cur_start is not None:
            end_val = float(me.group(1))
            if end_val > cur_start:
                intervals.append((cur_start, end_val))
            cur_start = None
    return intervals


def build_keep_segments(
    duration: float,
    silences: list[tuple[float, float]],
    pad: float = 0.14,
) -> list[tuple[float, float]]:
    """Invert silence intervals into natural breath-padded speech segments."""
    if duration <= 0.5 or not silences:
        return [(0.0, max(0.0, duration))]

    # Shrink each silence by breath padding on both sides so words are never clipped
    trimmed_silences: list[tuple[float, float]] = []
    for s0, s1 in sorted(silences):
        a = max(0.0, s0 + pad)
        b = min(duration, s1 - pad)
        if b - a >= 0.35:
            trimmed_silences.append((a, b))

    if not trimmed_silences:
        return [(0.0, duration)]

    keep: list[tuple[float, float]] = []
    cursor = 0.0
    for s0, s1 in trimmed_silences:
        if s0 > cursor + 0.05:
            keep.append((cursor, s0))
        cursor = max(cursor, s1)
    if duration > cursor + 0.05:
        keep.append((cursor, duration))

    # Merge any tiny gaps (<0.2s) for smooth playback
    merged: list[tuple[float, float]] = []
    for k0, k1 in keep:
        if merged and k0 - merged[-1][1] < 0.2:
            merged[-1] = (merged[-1][0], k1)
        else:
            merged.append((k0, k1))
    return merged or [(0.0, duration)]


def remap_timestamp(t: float, keep_segments: list[tuple[float, float]]) -> float:
    """Map an original clip timestamp onto the jump-cut compressed timeline."""
    acc = 0.0
    for k0, k1 in keep_segments:
        if t <= k0:
            return round(acc, 3)
        if t <= k1:
            return round(acc + (t - k0), 3)
        acc += k1 - k0
    return round(acc, 3)


def remap_cues_to_keep_segments(cues: list[dict], keep_segments: list[tuple[float, float]]) -> list[dict]:
    """Adjust all relative caption timestamps so subtitles remain 100% lip-synced after jump-cuts."""
    out: list[dict] = []
    for c in cues:
        s0 = float(c.get("rel_start", c.get("start_sec", 0.0)))
        s1 = float(c.get("rel_end", c.get("end_sec", s0 + 0.5)))
        ns0 = remap_timestamp(s0, keep_segments)
        ns1 = remap_timestamp(s1, keep_segments)
        if ns1 <= ns0 + 0.04:
            continue
        item = dict(c)
        item["rel_start"] = ns0
        item["rel_end"] = ns1
        out.append(item)
    return out


def trim_dead_air_and_remap_cues(
    input_video: Path | str,
    output_video: Path | str,
    cues: list[dict],
    duration: float,
    noise_db: float = -32.0,
    min_silence: float = 0.75,
) -> tuple[Path, list[dict], float]:
    """Cut dead pauses cleanly in one FFmpeg pass and remap captions; returns (video_path, cues, secs_saved)."""
    in_path = Path(input_video)
    out_path = Path(output_video)

    silences = detect_silence_intervals(in_path, noise_db=noise_db, min_silence=min_silence)
    keep = build_keep_segments(duration, silences, pad=0.14)
    kept_total = sum(k1 - k0 for k0, k1 in keep)
    saved = max(0.0, duration - kept_total)

    # Skip re-encoding if savings are tiny or too fragmented
    if saved < 1.2 or len(keep) <= 1 or len(keep) > 35:
        return in_path, cues, 0.0

    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    for idx, (k0, k1) in enumerate(keep):
        filter_parts.append(f"[0:v]trim=start={k0:.3f}:end={k1:.3f},setpts=PTS-STARTPTS[v{idx}]")
        filter_parts.append(f"[0:a]atrim=start={k0:.3f}:end={k1:.3f},asetpts=PTS-STARTPTS[a{idx}]")
        concat_inputs.append(f"[v{idx}][a{idx}]")

    fc = ";".join(filter_parts) + ";" + "".join(concat_inputs) + f"concat=n={len(keep)}:v=1:a=1[vout][aout]"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-y",
        "-i",
        str(in_path),
        "-filter_complex",
        fc,
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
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
        return in_path, cues, 0.0

    remapped = remap_cues_to_keep_segments(cues, keep)
    return out_path, remapped, round(saved, 2)
