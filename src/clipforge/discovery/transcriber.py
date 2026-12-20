"""Transcription, YouTube rolling-VTT deduplication & word-accurate synchronized reel subtitle generator."""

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
                "start_sec": round(s_sec, 3),
                "end_sec": round(max(s_sec + 0.35, e_sec), 3),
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
        rel_end = min(duration, max(rel_start + 0.4, e_sec - clip_start_sec))
        sliced.append({"rel_start": round(rel_start, 3), "rel_end": round(rel_end, 3), "text": cue["text"]})
    return sliced


def _split_single_line_groups(words: list[str], max_words: int = 3, max_chars: int = 18) -> list[list[int]]:
    """Group word indices so EVERY cue fits cleanly on ONE steady line (never jumps up/down!)."""
    groups: list[list[int]] = []
    cur: list[int] = []
    cur_len = 0
    for idx, w in enumerate(words):
        add_len = len(w) + (1 if cur else 0)
        if cur and (len(cur) >= max_words or (cur_len + add_len) > max_chars):
            groups.append(cur)
            cur = [idx]
            cur_len = len(w)
        else:
            cur.append(idx)
            cur_len += add_len
    if cur:
        groups.append(cur)
    return groups


def chunk_cues_for_reels(
    sliced_cues: list[dict],
    max_words: int = 3,
    color: str = "yellow",
    fontsize: int = 64,
    max_cues: int | None = None,
    max_chars: int = 18,
) -> list[SubtitleCue]:
    """Split EVERY utterance into tight, single-line, zero-drift voice-locked pop captions."""
    pop_cues: list[SubtitleCue] = []
    items = [c for c in (sliced_cues or []) if str(c.get("text", "")).strip()]
    prev_end = 0.0

    for i, item in enumerate(items):
        if max_cues is not None and len(pop_cues) >= max_cues:
            break
        words = re.sub(r"\s+", " ", str(item["text"])).strip().split()
        if not words:
            continue

        raw_start = max(0.0, float(item.get("rel_start", item.get("start_sec", 0.0))))
        raw_end = float(item.get("rel_end", item.get("end_sec", raw_start + 1.0)))

        # CRITICAL ZERO-DRIFT GUARD: never let a cue overrun into the next utterance!
        next_start = None
        if i + 1 < len(items):
            next_start = float(items[i + 1].get("rel_start", items[i + 1].get("start_sec", raw_end)))

        # Clamp start cleanly without cumulative drift (trim previous cue end instead of delaying current cue!)
        start = raw_start
        if pop_cues and start < prev_end:
            prev_c = pop_cues[-1]
            trimmed_prev_end = max(prev_c.start + 0.12, round(start - 0.01, 3))
            pop_cues[-1] = SubtitleCue(
                start=prev_c.start,
                end=trimmed_prev_end,
                text=prev_c.text,
                color=prev_c.color,
                fontsize=prev_c.fontsize,
                word_timings=prev_c.word_timings,
            )
            start = max(trimmed_prev_end, start)

        end = max(start + 0.25, raw_end)
        if next_start is not None and next_start > start + 0.2:
            end = min(end, next_start - 0.01)

        # Check if exact per-word Whisper timestamps exist and align with word count
        raw_word_objs = item.get("words") or []
        exact_word_times: list[tuple[float, float]] | None = None
        if len(raw_word_objs) == len(words) and len(words) > 0:
            exact_word_times = [
                (
                    max(0.0, float(w.get("start", start))),
                    max(float(w.get("start", start)) + 0.08, float(w.get("end", end))),
                )
                for w in raw_word_objs
            ]

        groups = _split_single_line_groups(words, max_words=max_words, max_chars=max_chars)
        total_chars = max(1, sum(len(words[idx]) for g in groups for idx in g))
        cursor = start

        for g_idx, g in enumerate(groups):
            if max_cues is not None and len(pop_cues) >= max_cues:
                break
            chunk_words = [words[idx] for idx in g]
            chunk_txt = " ".join(chunk_words)
            display_txt = chunk_txt.upper() if chunk_txt.isascii() else chunk_txt
            disp_words = display_txt.split()

            if exact_word_times is not None:
                c_start = round(exact_word_times[g[0]][0], 3)
                c_end = round(exact_word_times[g[-1]][1], 3)
                if g_idx + 1 < len(groups):
                    nxt_w_s = exact_word_times[groups[g_idx + 1][0]][0]
                    if nxt_w_s > c_start + 0.1:
                        c_end = round(min(c_end, nxt_w_s - 0.01), 3)
                if c_end <= c_start + 0.08:
                    c_end = round(c_start + 0.22, 3)
                w_timings = tuple(
                    (
                        disp_words[k],
                        round(exact_word_times[g[k]][0], 3),
                        round(exact_word_times[g[k]][1], 3),
                    )
                    for k in range(min(len(disp_words), len(g)))
                )
            else:
                # Character-weighted proportional timing (much tighter to real speech speed than equal split!)
                g_chars = sum(len(w) for w in chunk_words)
                frac = g_chars / total_chars
                g_dur = max(0.18, (end - start) * frac)
                c_start = round(cursor, 3)
                c_end = round(end if g_idx == len(groups) - 1 else min(end, cursor + g_dur), 3)
                if c_end <= c_start + 0.08:
                    c_end = round(c_start + 0.22, 3)
                cursor = c_end
                # Character-weighted word timings inside this chunk
                w_sum = max(1, sum(len(w) for w in disp_words))
                w_cur = c_start
                wt_list = []
                for k, dw in enumerate(disp_words):
                    w_dur = (c_end - c_start) * (len(dw) / w_sum)
                    w_end = c_end if k == len(disp_words) - 1 else round(w_cur + w_dur, 3)
                    wt_list.append((dw, round(w_cur, 3), max(round(w_cur + 0.05, 3), w_end)))
                    w_cur = w_end
                w_timings = tuple(wt_list)

            pop_cues.append(
                SubtitleCue(
                    start=c_start,
                    end=c_end,
                    text=display_txt,
                    color=color,
                    fontsize=fontsize,
                    word_timings=w_timings,
                )
            )
            prev_end = c_end

    return pop_cues


def _hex_to_ass_bgr(hex_or_name: str) -> str:
    named = {
        "yellow": "#FACC15",
        "white": "#FFFFFF",
        "red": "#EF4444",
        "cyan": "#22D3EE",
        "gold": "#FBBF24",
        "lime": "#A3E635",
    }
    h = named.get(hex_or_name.strip().lower(), hex_or_name.strip()).lstrip("#")
    if len(h) != 6:
        h = "FACC15"
    rr, gg, bb = h[0:2], h[2:4], h[4:6]
    return f"&H00{bb}{gg}{rr}".upper()


def _fmt_ass_ts(seconds: float) -> str:
    sec = max(0.0, float(seconds))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def write_ass_file(
    cues: list[SubtitleCue],
    output_ass: Path | str,
    highlight_color: str = "#FACC15",
    margin_v: int = 365,
    font_name: str = "Segoe UI Black",
    font_size: int = 64,
) -> Path:
    """Write a rock-steady single-line 1080x1920 .ass subtitle file with exact word-synced pop highlight."""
    dest = Path(output_ass)
    dest.parent.mkdir(parents=True, exist_ok=True)
    hl_bgr = _hex_to_ass_bgr(highlight_color)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Viral,{font_name},{font_size},&H00FFFFFF,{hl_bgr},&H00000000,&H90000000,-1,0,0,0,100,100,1,0,1,7,4,2,55,55,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for c in cues:
        raw_txt = c.text.replace("{", "").replace("}", "").replace("\n", " ").strip()
        words = raw_txt.split()
        if not words:
            continue
        if len(words) == 1:
            events.append(
                f"Dialogue: 0,{_fmt_ass_ts(c.start)},{_fmt_ass_ts(c.end)},Viral,,0,0,0,,{{\\c{hl_bgr}&}}{words[0]}"
            )
            continue

        # Use exact word-level Whisper timestamps when available for millisecond voice lock!
        wt = getattr(c, "word_timings", ()) or ()
        if len(wt) == len(words):
            for w_idx in range(len(words)):
                ws = float(wt[w_idx][1])
                if w_idx + 1 < len(words):
                    we = max(ws + 0.05, float(wt[w_idx + 1][1]))
                else:
                    we = max(ws + 0.08, float(c.end))
                parts = []
                for j, w in enumerate(words):
                    if j == w_idx:
                        parts.append(f"{{\\c{hl_bgr}&\\fscx108\\fscy108}}{w}{{\\fscx100\\fscy100\\c&H00FFFFFF&}}")
                    else:
                        parts.append(w)
                events.append(f"Dialogue: 0,{_fmt_ass_ts(ws)},{_fmt_ass_ts(we)},Viral,,0,0,0,,{' '.join(parts)}")
        else:
            dur = max(0.25, float(c.end) - float(c.start))
            step = dur / len(words)
            for w_idx in range(len(words)):
                ws = c.start + w_idx * step
                we = c.end if (w_idx == len(words) - 1) else (ws + step)
                parts = []
                for j, w in enumerate(words):
                    if j == w_idx:
                        parts.append(f"{{\\c{hl_bgr}&\\fscx108\\fscy108}}{w}{{\\fscx100\\fscy100\\c&H00FFFFFF&}}")
                    else:
                        parts.append(w)
                events.append(f"Dialogue: 0,{_fmt_ass_ts(ws)},{_fmt_ass_ts(we)},Viral,,0,0,0,,{' '.join(parts)}")

    dest.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return dest


def resolve_local_whisper_model(model_size: str = "tiny", download_root: Path | None = None) -> Path | None:
    """Locate an already-present offline faster-whisper model folder (avoids HuggingFace HTTP 429 completely!)."""
    import sys

    candidates: list[Path] = []
    if download_root:
        candidates.append(Path(download_root) / f"faster-whisper-{model_size}")
        candidates.append(Path(download_root) / model_size)
        # Also check HF snapshot layout inside download_root
        hf_snaps = Path(download_root) / f"models--Systran--faster-whisper-{model_size}" / "snapshots"
        if hf_snaps.exists():
            candidates.extend(sorted(hf_snaps.iterdir(), reverse=True))

    # Bundled offline model inside frozen PyInstaller EXE directory
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "models" / f"faster-whisper-{model_size}")
        candidates.append(exe_dir / "_internal" / "models" / f"faster-whisper-{model_size}")

    # Repo-local bundled models directory (dev mode)
    repo_root = Path(__file__).resolve().parents[3]
    candidates.append(repo_root / "models" / f"faster-whisper-{model_size}")

    # Standard user HuggingFace cache (avoids redundant 75 MB download & 429!)
    hf_cache = Path.home() / ".cache" / "huggingface" / "hub" / f"models--Systran--faster-whisper-{model_size}" / "snapshots"
    if hf_cache.exists():
        candidates.extend(sorted(hf_cache.iterdir(), reverse=True))

    for cand in candidates:
        if cand.is_dir() and (cand / "model.bin").exists() and (cand / "config.json").exists():
            return cand
    return None


def transcribe_video_local(
    video_path: Path | str,
    model_size: str = "tiny",
    download_root: Path | None = None,
    word_timestamps: bool = True,
    language_mode: str = "auto",
    progress_cb=None,
    total_duration: float = 0.0,
) -> list[dict]:
    """Transcribe video offline via faster-whisper with bundled local model, word_timestamps, VAD fallback & live %."""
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

        local_model_dir = resolve_local_whisper_model(model_size=model_size, download_root=download_root)
        if local_model_dir is not None:
            model = WhisperModel(str(local_model_dir), device="cpu", compute_type="int8", local_files_only=True)
        else:
            kwargs = {"device": "cpu", "compute_type": "int8"}
            if download_root:
                download_root.mkdir(parents=True, exist_ok=True)
                kwargs["download_root"] = str(download_root)
            model = WhisperModel(model_size, **kwargs)
        trans_kwargs: dict = {
            "beam_size": 1,
            "word_timestamps": word_timestamps,
        }
        if language_mode == "english":
            trans_kwargs["language"] = "en"

        try:
            segments_iter, info = model.transcribe(str(wav_path), vad_filter=True, **trans_kwargs)
        except Exception:
            # Safe fallback when PyInstaller/ONNX silero_vad asset is missing or raises runtime error
            segments_iter, info = model.transcribe(str(wav_path), vad_filter=False, **trans_kwargs)

        dur_ref = max(1.0, float(total_duration or getattr(info, "duration", 0.0) or 1.0))
        detected_lang = str(getattr(info, "language", "") or "").lower()
        out = []
        last_pct_reported = -5.0
        for seg in segments_iter:
            if progress_cb:
                pct = max(0.0, min(99.0, (float(seg.end) / dur_ref) * 100.0))
                if pct - last_pct_reported >= 2.0:
                    last_pct_reported = pct
                    progress_cb(pct, f"Transcribing {pct:.0f}% ({float(seg.end):.0f}s / {dur_ref:.0f}s)")
            text = (seg.text or "").strip()
            if not text:
                continue
            words_list = []
            if word_timestamps and getattr(seg, "words", None):
                for w in seg.words:
                    wt = (w.word or "").strip()
                    if wt:
                        words_list.append(
                            {
                                "word": wt,
                                "start": round(float(w.start), 3),
                                "end": round(float(w.end), 3),
                            }
                        )
            out.append(
                {
                    "start": _fmt_srt_ts(float(seg.start)).replace(",", "."),
                    "end": _fmt_srt_ts(float(seg.end)).replace(",", "."),
                    "rel_start": round(float(seg.start), 3),
                    "rel_end": round(float(seg.end), 3),
                    "start_sec": round(float(seg.start), 3),
                    "end_sec": round(float(seg.end), 3),
                    "text": text,
                    "words": words_list,
                    "detected_language": detected_lang,
                }
            )
        if progress_cb:
            progress_cb(100.0, f"Transcription complete ({len(out)} synced segments)")
        return out
    finally:
        if wav_path.exists():
            try:
                wav_path.unlink()
            except Exception:
                pass


def parse_srt_text_to_cues(srt_text: str, color: str = "yellow", fontsize: int = 62) -> list[SubtitleCue]:
    """Parse user-edited .srt text back into SubtitleCue objects for 1-click caption re-burning."""
    cues: list[SubtitleCue] = []
    blocks = re.split(r"\n\s*\n", (srt_text or "").replace("\r\n", "\n").strip())
    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not lines:
            continue
        ts_idx = 0
        if "-->" not in lines[0] and len(lines) > 1 and "-->" in lines[1]:
            ts_idx = 1
        if "-->" not in lines[ts_idx]:
            continue
        parts = lines[ts_idx].split("-->")
        if len(parts) != 2:
            continue
        try:
            s_sec = timestamp_to_seconds(parts[0].strip().replace(",", "."))
            e_sec = timestamp_to_seconds(parts[1].strip().replace(",", "."))
        except Exception:
            continue
        txt = " ".join(lines[ts_idx + 1 :]).strip()
        if txt:
            cues.append(SubtitleCue(start=round(s_sec, 3), end=round(max(s_sec + 0.2, e_sec), 3), text=txt, color=color, fontsize=fontsize))
    return cues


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
