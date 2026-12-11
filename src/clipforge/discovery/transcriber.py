"""Transcription, YouTube rolling-VTT deduplication & synchronized reel subtitle generator."""

from pathlib import Path
import re
import subprocess

from clipforge.discovery.subtitle_peaks import timestamp_to_seconds
from clipforge.editor.renderer import SubtitleCue


def deduplicate_vtt_cues(cues: list[dict]) -> list[dict]:
    """Strip YouTube 10ms flash frames and rolling 2-line caption repetitions across a full VOD."""
    cleaned: list[dict] = []
    prev_norm = ""

    for cue in cues or []:
        s_sec = float(cue["start_sec"]) if "start_sec" in cue else timestamp_to_seconds(cue["start"])
        if "end_sec" in cue:
            e_sec = float(cue["end_sec"])
        elif "end" in cue:
            e_sec = timestamp_to_seconds(cue["end"])
        else:
            e_sec = s_sec + 3.0

        if (e_sec - s_sec) < 0.15:
            continue

        raw_text = re.sub(r"\s+", " ", str(cue.get("text", ""))).strip()
        if not raw_text:
            continue

        norm = raw_text.lower()
        if prev_norm and norm == prev_norm:
            continue
        if prev_norm and norm.startswith(prev_norm):
            raw_text = raw_text[len(prev_norm) :].strip()
        elif prev_norm:
            prev_words = prev_norm.split()
            cur_words = raw_text.split()
            overlap = 0
            for k in range(min(len(prev_words), len(cur_words)), 1, -1):
                if [w.lower() for w in cur_words[:k]] == prev_words[-k:]:
                    overlap = k
                    break
            if overlap > 0:
                raw_text = " ".join(cur_words[overlap:]).strip()

        if not raw_text:
            continue
        prev_norm = norm
        cleaned.append(
            {
                "start_sec": round(s_sec, 2),
                "end_sec": round(max(s_sec + 0.5, e_sec), 2),
                "text": raw_text,
            }
        )
    return cleaned


def slice_cues_for_window(cues: list[dict], clip_start_sec: float, clip_end_sec: float) -> list[dict]:
    """Extract deduplicated subtitle cues falling inside [clip_start_sec, clip_end_sec]."""
    deduped = deduplicate_vtt_cues(cues)
    sliced: list[dict] = []
    duration = max(1.0, clip_end_sec - clip_start_sec)
    for cue in deduped:
        s_sec = cue["start_sec"]
        e_sec = cue["end_sec"]
        if e_sec <= clip_start_sec or s_sec >= clip_end_sec:
            continue
        rel_start = max(0.0, s_sec - clip_start_sec)
        rel_end = min(duration, max(rel_start + 0.7, e_sec - clip_start_sec))
        sliced.append({"rel_start": rel_start, "rel_end": rel_end, "text": cue["text"]})
    return sliced


def chunk_cues_for_reels(
    sliced_cues: list[dict],
    max_words: int = 3,
    color: str = "yellow",
    fontsize: int = 54,
    max_cues: int = 42,
) -> list[SubtitleCue]:
    """Split sentences into crisp 3-word vertical reel captions that fit cleanly inside 1080px."""
    pop_cues: list[SubtitleCue] = []
    last_end = 0.0

    for item in sliced_cues:
        if len(pop_cues) >= max_cues:
            break
        words = re.sub(r"\s+", " ", item["text"]).strip().split()
        if not words:
            continue
        chunks = [" ".join(words[i : i + max_words]) for i in range(0, len(words), max_words)]
        start = max(last_end, float(item["rel_start"]))
        end = max(start + 0.55 * len(chunks), float(item["rel_end"]))
        step = (end - start) / len(chunks)
        for idx, chunk in enumerate(chunks):
            if len(pop_cues) >= max_cues:
                break
            c_start = round(start + idx * step, 2)
            c_end = round(min(end, c_start + max(0.5, step)), 2)
            if c_end <= c_start:
                c_end = round(c_start + 0.55, 2)
            display_txt = chunk.upper() if chunk.isascii() else chunk
            pop_cues.append(SubtitleCue(start=c_start, end=c_end, text=display_txt, color=color, fontsize=fontsize))
            last_end = c_end
    return pop_cues


def transcribe_video_local(video_path: Path | str, model_size: str = "tiny", download_root: Path | None = None) -> list[dict]:
    """Transcribe a video or audio clip offline using faster-whisper (100% free, zero API cost)."""
    vid = Path(video_path)
    wav_path = vid.with_suffix(".tmp16k.wav")
    try:
        subprocess.run(
            ["ffmpeg", "-nostdin", "-y", "-i", str(vid), "-vn", "-ac", "1", "-ar", "16000", str(wav_path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
        )
        from faster_whisper import WhisperModel

        kwargs = {"device": "cpu", "compute_type": "int8"}
        if download_root:
            download_root.mkdir(parents=True, exist_ok=True)
            kwargs["download_root"] = str(download_root)
        model = WhisperModel(model_size, **kwargs)
        segments, _ = model.transcribe(str(wav_path), beam_size=1)
        out = []
        for seg in segments:
            text = (seg.text or "").strip()
            if text:
                out.append(
                    {
                        "start": _fmt_srt_ts(float(seg.start)).replace(",", "."),
                        "end": _fmt_srt_ts(float(seg.end)).replace(",", "."),
                        "rel_start": float(seg.start),
                        "rel_end": float(seg.end),
                        "start_sec": float(seg.start),
                        "end_sec": float(seg.end),
                        "text": text,
                    }
                )
        return out
    finally:
        if wav_path.exists():
            try:
                wav_path.unlink()
            except Exception:
                pass


def _fmt_srt_ts(seconds: float) -> str:
    ms = int(round((seconds - int(seconds)) * 1000))
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt_file(cues: list[SubtitleCue], output_srt: Path | str) -> Path:
    """Save synchronized captions as an .srt sidecar file alongside the rendered video."""
    dest = Path(output_srt)
    dest.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for idx, c in enumerate(cues, start=1):
        lines.append(f"{idx}\n{_fmt_srt_ts(c.start)} --> {_fmt_srt_ts(c.end)}\n{c.text}\n")
    dest.write_text("\n".join(lines), encoding="utf-8")
    return dest
