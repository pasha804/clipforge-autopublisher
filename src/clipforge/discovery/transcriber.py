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


def _clean_caption_text(text: str) -> str:
    """Strip Whisper stutter ellipses/garbage punctuation while keeping normal words crisp."""
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    cleaned = re.sub(r"^\.{2,}\s*", "", cleaned)
    cleaned = re.sub(r"\s*\.{2,}$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def sanitize_subtitle_cues(cues: list[SubtitleCue], min_duration: float = 0.24) -> list[SubtitleCue]:
    """Guarantee strictly monotonic, non-overlapping cues with readable duration (zero jumping, zero blinking)."""
    if not cues:
        return []
    ordered = sorted(
        (c for c in cues if _clean_caption_text(c.text)),
        key=lambda c: (float(c.start), float(c.end)),
    )
    sanitized: list[SubtitleCue] = []
    min_gap = 0.01

    for c in ordered:
        txt = _clean_caption_text(c.text)
        if not txt:
            continue
        s = max(0.0, round(float(c.start), 3))
        e = max(s + 0.05, round(float(c.end), 3))
        if sanitized:
            prev = sanitized[-1]
            if s < prev.end + min_gap:
                # If previous cue is long enough, trim it cleanly; otherwise push this cue start forward
                if (s - prev.start) >= min_duration:
                    trimmed_prev_end = round(s - min_gap, 3)
                    sanitized[-1] = SubtitleCue(
                        start=prev.start,
                        end=trimmed_prev_end,
                        text=prev.text,
                        color=prev.color,
                        fontsize=prev.fontsize,
                        word_timings=tuple(
                            (w, min(ws, trimmed_prev_end - 0.04), min(we, trimmed_prev_end))
                            for w, ws, we in (prev.word_timings or ())
                            if ws < trimmed_prev_end - 0.02
                        ),
                    )
                else:
                    s = round(prev.end + min_gap, 3)
                    if e < s + min_duration:
                        e = round(s + min_duration, 3)
        if (e - s) < min_duration:
            e = round(s + min_duration, 3)

        # Clamp word_timings strictly inside [s, e] and monotonic
        clean_wt: list[tuple[str, float, float]] = []
        w_cursor = s
        for w_txt, ws, we in (c.word_timings or ()):
            wt_clean = _clean_caption_text(w_txt)
            if not wt_clean:
                continue
            ws_c = max(w_cursor, min(e - 0.04, round(float(ws), 3)))
            we_c = max(ws_c + 0.04, min(e, round(float(we), 3)))
            clean_wt.append((wt_clean, ws_c, we_c))
            w_cursor = we_c

        sanitized.append(
            SubtitleCue(
                start=s,
                end=e,
                text=txt,
                color=c.color,
                fontsize=c.fontsize,
                word_timings=tuple(clean_wt),
            )
        )
    return sanitized


def chunk_cues_for_reels(
    sliced_cues: list[dict],
    max_words: int = 3,
    color: str = "yellow",
    fontsize: int = 64,
    max_cues: int | None = None,
    max_chars: int = 18,
) -> list[SubtitleCue]:
    """Split EVERY utterance into tight, single-line, zero-drift, zero-overlap voice-locked pop captions."""
    pop_cues: list[SubtitleCue] = []
    items = [c for c in (sliced_cues or []) if _clean_caption_text(str(c.get("text", "")))]
    prev_end = 0.0

    for i, item in enumerate(items):
        if max_cues is not None and len(pop_cues) >= max_cues:
            break
        cleaned_item_txt = _clean_caption_text(str(item["text"]))
        words = cleaned_item_txt.split()
        if not words:
            continue

        raw_start = max(0.0, float(item.get("rel_start", item.get("start_sec", 0.0))))
        raw_end = float(item.get("rel_end", item.get("end_sec", raw_start + 1.0)))

        # CRITICAL ZERO-DRIFT GUARD: never let a cue overrun into the next utterance!
        next_start = None
        if i + 1 < len(items):
            next_start = float(items[i + 1].get("rel_start", items[i + 1].get("start_sec", raw_end)))

        start = max(raw_start, prev_end + 0.01) if pop_cues and raw_start < prev_end else raw_start
        end = max(start + 0.25, raw_end)
        if next_start is not None and next_start > start + 0.25:
            end = min(end, next_start - 0.01)

        # Check if exact per-word Whisper timestamps exist and align with word count
        raw_word_objs = item.get("words") or []
        exact_word_times: list[tuple[float, float]] | None = None
        if len(raw_word_objs) == len(words) and len(words) > 0:
            # Verify Whisper word timestamps are sane (not collapsed onto the same millisecond!)
            monotonic_ok = True
            prev_ws = -1.0
            cand_wt: list[tuple[float, float]] = []
            for w in raw_word_objs:
                ws = max(0.0, float(w.get("start", start)))
                we = max(ws + 0.06, float(w.get("end", end)))
                if ws < prev_ws:
                    monotonic_ok = False
                    break
                cand_wt.append((ws, we))
                prev_ws = ws
            span = (cand_wt[-1][1] - cand_wt[0][0]) if cand_wt else 0.0
            if monotonic_ok and span >= max(0.25, 0.08 * len(words)):
                exact_word_times = cand_wt

        groups = _split_single_line_groups(words, max_words=max_words, max_chars=max_chars)
        total_chars = max(1, sum(len(words[idx]) for g in groups for idx in g))
        cursor = start

        for g_idx, g in enumerate(groups):
            if max_cues is not None and len(pop_cues) >= max_cues:
                break
            chunk_words = [_clean_caption_text(words[idx]) for idx in g if _clean_caption_text(words[idx])]
            if not chunk_words:
                continue
            chunk_txt = " ".join(chunk_words)
            display_txt = chunk_txt.upper() if chunk_txt.isascii() else chunk_txt
            disp_words = display_txt.split()

            if exact_word_times is not None and len(disp_words) == len(g):
                c_start = max(prev_end + 0.01 if pop_cues else 0.0, round(exact_word_times[g[0]][0], 3))
                c_end = round(exact_word_times[g[-1]][1], 3)
                if g_idx + 1 < len(groups):
                    nxt_w_s = exact_word_times[groups[g_idx + 1][0]][0]
                    if nxt_w_s > c_start + 0.22:
                        c_end = round(min(c_end, nxt_w_s - 0.01), 3)
                if c_end <= c_start + 0.22:
                    c_end = round(c_start + 0.26, 3)
                w_timings = tuple(
                    (
                        disp_words[k],
                        max(c_start, round(exact_word_times[g[k]][0], 3)),
                        min(c_end, max(c_start + 0.05, round(exact_word_times[g[k]][1], 3))),
                    )
                    for k in range(len(disp_words))
                )
            else:
                # Character-weighted proportional timing (tight to speech speed, zero collapse!)
                g_chars = sum(len(w) for w in chunk_words)
                frac = g_chars / total_chars
                g_dur = max(0.26, (end - start) * frac)
                c_start = max(prev_end + 0.01 if pop_cues else 0.0, round(cursor, 3))
                c_end = round(end if g_idx == len(groups) - 1 else max(c_start + 0.26, min(end, c_start + g_dur)), 3)
                if c_end <= c_start + 0.22:
                    c_end = round(c_start + 0.26, 3)
                cursor = c_end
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

    return sanitize_subtitle_cues(pop_cues, min_duration=0.24)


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
    font_size: int = 62,
) -> Path:
    """Write a rock-steady single-line 1080x1920 .ass file with fixed anchor (ZERO jump, ZERO blink)."""
    dest = Path(output_ass)
    dest.parent.mkdir(parents=True, exist_ok=True)
    hl_bgr = _hex_to_ass_bgr(highlight_color)
    locked_y = max(200, min(1820, 1920 - int(margin_v)))
    pos_tag = f"{{\\an2\\pos(540,{locked_y})}}"
    safe_cues = sanitize_subtitle_cues(list(cues or []), min_duration=0.22)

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
    last_ev_end = 0.0

    def _emit(ws: float, we: float, txt: str) -> None:
        nonlocal last_ev_end
        s = max(round(last_ev_end, 3), round(float(ws), 3))
        e = round(float(we), 3)
        if e <= s + 0.07:
            return
        events.append(f"Dialogue: 0,{_fmt_ass_ts(s)},{_fmt_ass_ts(e)},Viral,,0,0,0,,{pos_tag}{txt}")
        last_ev_end = e

    for c in safe_cues:
        raw_txt = c.text.replace("{", "").replace("}", "").replace("\n", " ").strip()
        words = raw_txt.split()
        if not words:
            continue
        if len(words) == 1:
            _emit(c.start, c.end, f"{{\\c{hl_bgr}&}}{words[0]}")
            continue

        # Smooth steady color-pop highlight (NO scale wobble \fscx108 -> zero jitter/blink!)
        wt = getattr(c, "word_timings", ()) or ()
        dur = max(0.24, float(c.end) - float(c.start))
        if len(wt) == len(words):
            step_starts = [max(float(c.start), float(wt[k][1])) for k in range(len(words))]
        else:
            step = dur / len(words)
            step_starts = [float(c.start) + k * step for k in range(len(words))]

        # Enforce strictly increasing word starts with minimum visible highlight (>= 0.08s)
        for w_idx in range(len(words)):
            ws = step_starts[w_idx]
            if w_idx == 0:
                ws = float(c.start)
            we = float(c.end) if w_idx == len(words) - 1 else step_starts[w_idx + 1]
            if we <= ws + 0.08:
                we = min(float(c.end), ws + 0.12)
            parts = [
                f"{{\\c{hl_bgr}&}}{w}{{\\c&H00FFFFFF&}}" if j == w_idx else w
                for j, w in enumerate(words)
            ]
            _emit(ws, we, " ".join(parts))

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
    source_language: str = "",
    progress_cb=None,
    total_duration: float = 0.0,
) -> list[dict]:
    """Transcribe video offline via faster-whisper (prefers cached base/small for UR/HI, zero skipped intros)."""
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

        # Prefer sharper locally-cached base/small models when available (especially for Hindi/Urdu/Hinglish!)
        local_model_dir = None
        if model_size in ("auto", "tiny") and (language_mode in ("roman_urdu", "auto")):
            for cand_size in ("base", "tiny"):
                local_model_dir = resolve_local_whisper_model(model_size=cand_size, download_root=download_root)
                if local_model_dir is not None:
                    break
        else:
            local_model_dir = resolve_local_whisper_model(model_size=model_size, download_root=download_root)

        if local_model_dir is not None:
            model = WhisperModel(str(local_model_dir), device="cpu", compute_type="int8", local_files_only=True)
        else:
            kwargs = {"device": "cpu", "compute_type": "int8"}
            if download_root:
                download_root.mkdir(parents=True, exist_ok=True)
                kwargs["download_root"] = str(download_root)
            model = WhisperModel("tiny" if model_size == "auto" else model_size, **kwargs)

        trans_kwargs: dict = {
            "task": "transcribe",  # NEVER translate Urdu/Hindi into English!
            "beam_size": 1,
            "word_timestamps": word_timestamps,
            "condition_on_previous_text": False,
        }
        src_lang = (source_language or "").strip().lower().split("-")[0]
        if language_mode == "english":
            trans_kwargs["language"] = "en"
        elif src_lang in ("hi", "ur", "pa", "bn", "ta", "te"):
            trans_kwargs["language"] = src_lang
        elif language_mode == "roman_urdu":
            trans_kwargs["language"] = "hi"

        def _collect(use_vad: bool) -> tuple[list[dict], str]:
            segments_iter, info = model.transcribe(str(wav_path), vad_filter=use_vad, **trans_kwargs)
            dur_ref = max(1.0, float(total_duration or getattr(info, "duration", 0.0) or 1.0))
            det_lang = str(getattr(info, "language", "") or "").lower()
            rows: list[dict] = []
            last_pct_reported = -5.0
            for seg in segments_iter:
                if progress_cb:
                    pct = max(0.0, min(99.0, (float(seg.end) / dur_ref) * 100.0))
                    if pct - last_pct_reported >= 2.0:
                        last_pct_reported = pct
                        progress_cb(pct, f"Transcribing {pct:.0f}% ({float(seg.end):.0f}s / {dur_ref:.0f}s)")
                text = _clean_caption_text(seg.text or "")
                if not text:
                    continue
                words_list = []
                if word_timestamps and getattr(seg, "words", None):
                    for w in seg.words:
                        wt = _clean_caption_text(w.word or "")
                        if wt:
                            words_list.append(
                                {
                                    "word": wt,
                                    "start": round(float(w.start), 3),
                                    "end": round(float(w.end), 3),
                                }
                            )
                rows.append(
                    {
                        "start": _fmt_srt_ts(float(seg.start)).replace(",", "."),
                        "end": _fmt_srt_ts(float(seg.end)).replace(",", "."),
                        "rel_start": round(float(seg.start), 3),
                        "rel_end": round(float(seg.end), 3),
                        "start_sec": round(float(seg.start), 3),
                        "end_sec": round(float(seg.end), 3),
                        "text": text,
                        "words": words_list,
                        "detected_language": det_lang,
                    }
                )
            return rows, det_lang

        try:
            out, _det = _collect(use_vad=True)
        except Exception:
            out, _det = _collect(use_vad=False)

        # ANTI-SKIP GUARD: if VAD accidentally dropped the first 8+ seconds or returned <2 cues on a real clip, retry without VAD!
        if (len(out) < 2 and total_duration >= 12.0) or (out and float(out[0]["rel_start"]) > 8.0 and total_duration >= 20.0):
            try:
                no_vad_out, _det2 = _collect(use_vad=False)
                if len(no_vad_out) > len(out) or (no_vad_out and out and no_vad_out[0]["rel_start"] < out[0]["rel_start"] - 3.0):
                    out = no_vad_out
            except Exception:
                pass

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
