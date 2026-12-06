"""Parse WebVTT captions and score peak excitement moments from long streams."""

from pathlib import Path
import re
from typing import Iterable


TIME_RANGE_RE = re.compile(r"(\d{2}:\d{2}:\d{2}\.\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}\.\d{3})")
TAG_RE = re.compile(r"<[^>]+>")

DEFAULT_KEYWORDS = [
    "police",
    "bhago",
    "run",
    "cash",
    "rich",
    "omg",
    "what",
    "jumpscare",
    "explosive",
    "khatam",
    "pagal",
    "no way",
    "wait",
    "bro",
]


def timestamp_to_seconds(ts: str) -> float:
    """Convert HH:MM:SS.mmm to total seconds."""
    hms, *ms_part = ts.split(".")
    parts = [int(p) for p in hms.split(":")]
    if len(parts) == 3:
        h, m, s = parts
    elif len(parts) == 2:
        h, m, s = 0, parts[0], parts[1]
    else:
        raise ValueError(f"Unsupported timestamp format: {ts}")
    ms = int(ms_part[0]) / 1000.0 if ms_part else 0.0
    return h * 3600 + m * 60 + s + ms


def parse_vtt_content(content: str) -> list[dict]:
    """Parse raw WebVTT string into normalized subtitle cue dictionaries."""
    blocks = re.split(r"\r?\n\s*\r?\n", content.strip())
    cues: list[dict] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        for idx, line in enumerate(lines):
            match = TIME_RANGE_RE.search(line)
            if not match:
                continue
            start, end = match.group(1), match.group(2)
            raw_text = " ".join(lines[idx + 1 :])
            clean_text = TAG_RE.sub("", raw_text).replace("&nbsp;", " ").strip()
            clean_text = re.sub(r"\s+", " ", clean_text)
            if clean_text:
                cues.append(
                    {
                        "start": start,
                        "end": end,
                        "start_sec": timestamp_to_seconds(start),
                        "text": clean_text,
                    }
                )
            break
    return cues


def parse_vtt_file(vtt_path: Path | str) -> list[dict]:
    """Load and parse a .vtt subtitle file."""
    text = Path(vtt_path).read_text(encoding="utf-8", errors="ignore")
    return parse_vtt_content(text)


def find_peak_moments(
    cues: Iterable[dict],
    keywords: Iterable[str] | None = None,
    dedup_window_seconds: int = 90,
) -> list[dict]:
    """Score subtitle cues for viral keywords/punctuation and group nearby cues."""
    kw_list = [k.lower() for k in (keywords or DEFAULT_KEYWORDS)]
    peaks: list[dict] = []
    last_bucket_start = -dedup_window_seconds - 1

    for cue in cues:
        text = cue.get("text", "")
        lower = text.lower()
        score = sum(1 for kw in kw_list if kw in lower)
        if "!" in text or "?" in text:
            score += 1
        if score == 0:
            continue

        start_sec = float(cue["start_sec"]) if "start_sec" in cue else timestamp_to_seconds(cue["start"])
        if start_sec - last_bucket_start < dedup_window_seconds and peaks:
            if score > peaks[-1]["score"]:
                peaks[-1]["score"] = score
            peaks[-1]["matched_texts"].append(text)
            continue

        last_bucket_start = start_sec
        peaks.append(
            {
                "start": cue.get("start", f"{int(start_sec)//3600:02d}:{(int(start_sec)%3600)//60:02d}:{int(start_sec)%60:02d}.000"),
                "end": cue.get("end", f"{int(start_sec+4)//3600:02d}:{(int(start_sec+4)%3600)//60:02d}:{int(start_sec+4)%60:02d}.000"),
                "start_sec": start_sec,
                "score": score,
                "text": text,
                "matched_texts": [text],
            }
        )

    peaks.sort(key=lambda item: (-item["score"], item["start_sec"]))
    return peaks
