"""BYOK Gemini Free API integration + local heuristic fallback for clip selection & SEO."""

import json
import re
import httpx

from clipforge.discovery.subtitle_peaks import find_peak_moments
from clipforge.publisher.seo_pack import generate_seo_pack


GEMINI_MODELS = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-flash-lite"]


def verify_gemini_api_key(api_key: str) -> tuple[bool, str]:
    """Ping Gemini generateContent endpoint with a minimal token prompt to validate buyer's key."""
    key = (api_key or "").strip()
    if not key:
        return False, "API key is empty."
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}"
    payload = {"contents": [{"parts": [{"text": "Reply OK"}]}], "generationConfig": {"maxOutputTokens": 8}}
    try:
        resp = httpx.post(url, json=payload, timeout=15.0)
        if resp.status_code == 200:
            return True, "Connected to Gemini API (gemini-2.5-flash ready)."
        # Fallback try 2.0-flash
        url2 = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}"
        resp2 = httpx.post(url2, json=payload, timeout=15.0)
        if resp2.status_code == 200:
            return True, "Connected to Gemini API (gemini-2.0-flash ready)."
        err_msg = resp.json().get("error", {}).get("message", resp.text[:180])
        return False, f"HTTP {resp.status_code}: {err_msg}"
    except Exception as exc:
        return False, f"Network error: {exc}"


def compress_transcript_for_llm(cues: list[dict], max_chars: int = 18000) -> str:
    """Format timestamped transcript compactly so an entire stream fits in 1 free Gemini request."""
    if not cues:
        return ""
    lines = []
    step = 1
    if len(cues) > 600:
        step = max(1, len(cues) // 450)
    total_len = 0
    for idx in range(0, len(cues), step):
        c = cues[idx]
        sec = int(float(c.get("start_sec", 0)))
        h, rem = divmod(sec, 3600)
        m, s = divmod(rem, 60)
        line = f"[{h:02d}:{m:02d}:{s:02d}] {c.get('text', '').strip()}"
        if total_len + len(line) + 1 > max_chars:
            break
        lines.append(line)
        total_len += len(line) + 1
    return "\n".join(lines)


def _extract_json_payload(raw_text: str) -> dict | list:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def _local_fallback_clips(
    cues: list[dict],
    video_title: str,
    streamer: str,
    game: str,
    clip_count: int,
    total_duration: float,
) -> dict:
    peaks = find_peak_moments(cues, dedup_window_seconds=60)
    selected = peaks[:clip_count]

    # If transcript has fewer peaks, evenly sample 48s windows across duration
    dur = max(60.0, float(total_duration or 120.0))
    while len(selected) < clip_count:
        idx = len(selected)
        start_s = min(max(0.0, dur - 50.0), (dur / (clip_count + 1)) * (idx + 1))
        selected.append(
            {
                "start_sec": start_s,
                "text": f"Highlight #{idx + 1} from {video_title}",
                "score": 1,
            }
        )

    clips = []
    for idx, p in enumerate(selected[:clip_count], start=1):
        start_sec = max(0.0, float(p["start_sec"]) - 5.0)
        end_sec = min(dur, start_sec + 48.0)
        if end_sec - start_sec < 20.0:
            end_sec = min(dur, start_sec + 35.0)
        hook = str(p.get("text", "Insane Viral Moment!")).strip()[:65]
        pack = generate_seo_pack(streamer=streamer, game=game, hook=hook)
        clips.append(
            {
                "clip_index": idx,
                "start_sec": round(start_sec, 1),
                "end_sec": round(end_sec, 1),
                "hook": hook,
                "header_top": f"{streamer.upper()} · {game.upper()}",
                "header_main": hook[:36].upper(),
                "reason": "Peak excitement score from stream transcript & audio cues.",
                **pack,
            }
        )
    return {"engine": "local-fallback", "clips": clips}


def analyze_transcript_for_clips(
    cues: list[dict],
    video_title: str,
    streamer: str,
    game: str,
    clip_count: int = 4,
    total_duration: float = 600.0,
    api_key: str = "",
) -> dict:
    """Use user's free Gemini API key to select N viral clips + SEO metadata, with local fallback."""
    key = (api_key or "").strip()
    if not key or not cues:
        return _local_fallback_clips(cues, video_title, streamer, game, clip_count, total_duration)

    transcript_text = compress_transcript_for_llm(cues)
    prompt = f"""You are an elite viral short-form editor for YouTube Shorts and TikTok.
Analyze the following timestamped transcript from "{video_title}" (Streamer/Creator: {streamer}, Topic/Game: {game}, Total Duration: {int(total_duration)}s).

Pick the EXACT TOP {clip_count} non-overlapping, funniest, most shocking, or highest-retention moments (each 35 to 55 seconds long).
Return STRICT JSON ONLY with this structure:
{{
  "clips": [
    {{
      "start_sec": 480,
      "end_sec": 532,
      "hook": "Short punchy viral hook sentence (max 8 words)",
      "header_main": "3-5 WORD SHORT BANNER",
      "reason": "Why this moment goes viral",
      "youtube_title": "Catchy SEO title under 95 chars #Shorts",
      "youtube_description": "2-line engaging description + 8 hashtags",
      "tiktok_caption": "Engaging TikTok caption + #fyp #viral + niche hashtags",
      "instagram_caption": "Reels caption + CTA + hashtags"
    }}
  ]
}}

Transcript:
{transcript_text}
"""

    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"},
        }
        try:
            resp = httpx.post(url, json=payload, timeout=45.0)
            if resp.status_code != 200:
                continue
            data = resp.json()
            text_out = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = _extract_json_payload(text_out)
            raw_clips = parsed.get("clips", []) if isinstance(parsed, dict) else parsed
            if not raw_clips:
                continue

            formatted = []
            for idx, item in enumerate(raw_clips[:clip_count], start=1):
                s = max(0.0, float(item.get("start_sec", 0)))
                e = min(float(total_duration or s + 50), max(s + 20.0, float(item.get("end_sec", s + 48))))
                if e - s > 58.0:
                    e = s + 55.0
                hook = str(item.get("hook", "Wait for the ending!")).strip()
                fallback_pack = generate_seo_pack(streamer=streamer, game=game, hook=hook)
                formatted.append(
                    {
                        "clip_index": idx,
                        "start_sec": round(s, 1),
                        "end_sec": round(e, 1),
                        "hook": hook,
                        "header_top": f"{streamer.upper()} · {game.upper()}",
                        "header_main": str(item.get("header_main") or hook[:32]).upper(),
                        "reason": str(item.get("reason", "AI-selected viral moment")),
                        "youtube_title": str(item.get("youtube_title") or fallback_pack["youtube_title"])[:100],
                        "youtube_description": str(item.get("youtube_description") or fallback_pack["youtube_description"]),
                        "tiktok_caption": str(item.get("tiktok_caption") or fallback_pack["tiktok_caption"]),
                        "instagram_caption": str(item.get("instagram_caption") or fallback_pack["instagram_caption"]),
                    }
                )
            if formatted:
                return {"engine": f"gemini:{model}", "clips": formatted}
        except Exception:
            continue

    return _local_fallback_clips(cues, video_title, streamer, game, clip_count, total_duration)
