"""Multi-provider BYOK AI engine (Gemini, Groq, OpenRouter) with live free-model auto-discovery."""

import json
import re
import httpx

from clipforge.discovery.subtitle_peaks import find_peak_moments
from clipforge.publisher.seo_pack import generate_seo_pack


GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-flash-lite-latest",
    "gemini-flash-latest",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
]
GROQ_MODELS = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
OPENROUTER_MODELS = [
    "openrouter/free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "google/gemini-2.0-flash-exp:free",
    "qwen/qwen-2.5-72b-instruct:free",
    "deepseek/deepseek-chat-v3-0324:free",
]

PROVIDER_META = {
    "gemini": {"label": "Google Gemini (Auto-Discover Free Flash)", "models": GEMINI_MODELS},
    "groq": {"label": "Groq Cloud (Free Fast Llama 3.3)", "models": GROQ_MODELS},
    "openrouter": {"label": "OpenRouter (Auto-Discover :free Models)", "models": OPENROUTER_MODELS},
}


def discover_gemini_models(api_key: str) -> list[str]:
    """Query Google AI Studio /v1beta/models so newly issued AQ./AIza keys always pick active Flash models."""
    key = (api_key or "").strip()
    if not key:
        return list(GEMINI_MODELS)
    try:
        resp = httpx.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={key}",
            timeout=12.0,
        )
        if resp.status_code != 200:
            return list(GEMINI_MODELS)
        raw_models = resp.json().get("models", [])
        usable = []
        skip_tokens = ("tts", "image", "embedding", "aqa", "vision", "audio", "robotics", "computer")
        for m in raw_models:
            methods = m.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            name = str(m.get("name", "")).replace("models/", "").strip()
            low = name.lower()
            if not name or any(tok in low for tok in skip_tokens):
                continue
            if "flash" in low or "gemini" in low:
                usable.append(name)

        if not usable:
            return list(GEMINI_MODELS)

        # Rank preferred newest flash-lite / flash models first
        ordered = []
        for pref in GEMINI_MODELS:
            if pref in usable and pref not in ordered:
                ordered.append(pref)
        for name in sorted(usable, reverse=True):
            if "flash" in name.lower() and name not in ordered:
                ordered.append(name)
        return ordered[:12] or list(GEMINI_MODELS)
    except Exception:
        return list(GEMINI_MODELS)


def discover_openrouter_free_models(api_key: str = "") -> list[str]:
    """Fetch currently live :free text models directly from OpenRouter's /api/v1/models catalog."""
    headers = {}
    if (api_key or "").strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"
    try:
        resp = httpx.get("https://openrouter.ai/api/v1/models", headers=headers, timeout=20.0)
        if resp.status_code != 200:
            return list(OPENROUTER_MODELS)
        items = resp.json().get("data", [])
        free_ids = []
        for item in items:
            mid = str(item.get("id", "")).strip()
            pricing = item.get("pricing") or {}
            is_zero = str(pricing.get("prompt", "")) in ("0", "0.0") and str(pricing.get("completion", "")) in ("0", "0.0")
            if mid and (mid.endswith(":free") or is_zero):
                if not any(bad in mid.lower() for bad in ("vision-only", "image", "audio", "embed")):
                    free_ids.append(mid)

        if not free_ids:
            return list(OPENROUTER_MODELS)

        # Prioritize strong JSON/instruction models + openrouter/free auto-router
        priority_keywords = ("llama-3.3", "gemini", "qwen", "deepseek", "mistral", "gemma")
        ranked = ["openrouter/free"]
        for kw in priority_keywords:
            for mid in free_ids:
                if kw in mid.lower() and mid not in ranked:
                    ranked.append(mid)
        for mid in free_ids:
            if mid not in ranked:
                ranked.append(mid)
        return ranked[:15]
    except Exception:
        return list(OPENROUTER_MODELS)


def discover_groq_models(api_key: str = "") -> list[str]:
    """Fetch active Groq chat models when an API key is provided."""
    key = (api_key or "").strip()
    if not key:
        return list(GROQ_MODELS)
    try:
        resp = httpx.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {key}"},
            timeout=12.0,
        )
        if resp.status_code != 200:
            return list(GROQ_MODELS)
        raw = [str(m.get("id", "")).strip() for m in resp.json().get("data", [])]
        chat = [
            m
            for m in raw
            if m and not any(tok in m.lower() for tok in ("whisper", "tts", "guard", "embed", "audio"))
        ]
        ordered = [m for m in GROQ_MODELS if m in chat]
        for m in chat:
            if m not in ordered:
                ordered.append(m)
        return ordered[:12] or list(GROQ_MODELS)
    except Exception:
        return list(GROQ_MODELS)


def discover_provider_models(provider: str, api_key: str = "") -> list[str]:
    prov = (provider or "gemini").strip().lower()
    if prov == "gemini":
        return discover_gemini_models(api_key)
    if prov == "openrouter":
        return discover_openrouter_free_models(api_key)
    if prov == "groq":
        return discover_groq_models(api_key)
    return []


def verify_gemini_api_key(api_key: str) -> tuple[bool, str]:
    """Ping Gemini generateContent endpoint with live model auto-discovery."""
    return verify_ai_api_key("gemini", api_key)


def verify_ai_api_key(provider: str, api_key: str, model: str = "") -> tuple[bool, str]:
    """Validate an API key against Gemini, Groq, or OpenRouter using auto-discovered active models."""
    prov = (provider or "gemini").strip().lower()
    key = (api_key or "").strip()
    if not key:
        return False, "API key is empty."

    if prov == "gemini":
        candidates = [model.strip()] if model.strip() else discover_gemini_models(key)[:4]
        payload = {"contents": [{"parts": [{"text": "Reply OK"}]}], "generationConfig": {"maxOutputTokens": 16}}
        last_status = 0
        last_err = ""
        for m in candidates:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={key}"
            try:
                resp = httpx.post(url, json=payload, timeout=15.0)
                if resp.status_code == 200:
                    return True, f"Connected to Gemini API ({m} ready)."
                last_status = resp.status_code
                try:
                    last_err = resp.json().get("error", {}).get("message", resp.text[:180])
                except Exception:
                    last_err = resp.text[:180]
            except Exception as exc:
                return False, f"Network error: {exc}"
        return False, f"HTTP {last_status}: {last_err}"

    if prov in ("groq", "openrouter"):
        endpoint = (
            "https://api.groq.com/openai/v1/chat/completions"
            if prov == "groq"
            else "https://openrouter.ai/api/v1/chat/completions"
        )
        if model.strip():
            candidates = [model.strip()]
        elif prov == "openrouter":
            candidates = discover_openrouter_free_models(key)[:4]
        else:
            candidates = discover_groq_models(key)[:3]

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        if prov == "openrouter":
            headers["HTTP-Referer"] = "https://github.com/pasha804/clipforge-autopublisher"
            headers["X-Title"] = "ClipForge Studio"

        last_status = 0
        last_err = ""
        for chosen_model in candidates:
            payload = {
                "model": chosen_model,
                "messages": [{"role": "user", "content": "Reply OK"}],
                "max_tokens": 12,
            }
            try:
                resp = httpx.post(endpoint, headers=headers, json=payload, timeout=18.0)
                if resp.status_code == 200:
                    return True, f"Connected to {prov.title()} ({chosen_model} ready)."
                last_status = resp.status_code
                try:
                    last_err = resp.json().get("error", {}).get("message", resp.text[:180])
                except Exception:
                    last_err = resp.text[:180]
            except Exception as exc:
                return False, f"Network error: {exc}"
        return False, f"HTTP {last_status}: {last_err}"

    return False, f"Unsupported AI provider '{provider}'."


def compress_transcript_for_llm(cues: list[dict], max_chars: int = 18000) -> str:
    """Format timestamped transcript compactly so an entire stream fits in 1 request."""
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
    start_idx = cleaned.find("{")
    if start_idx > 0 and cleaned.endswith("}"):
        cleaned = cleaned[start_idx:]
    return json.loads(cleaned)


def _format_clips_list(
    raw_clips: list,
    clip_count: int,
    streamer: str,
    game: str,
    total_duration: float,
) -> list[dict]:
    dur = max(10.0, float(total_duration or 120.0))
    formatted = []
    for idx, item in enumerate(raw_clips[:clip_count], start=1):
        s = max(0.0, min(dur - 5.0, float(item.get("start_sec", 0))))
        raw_end = float(item.get("end_sec", s + min(48.0, dur)))
        e = min(dur, max(s + min(15.0, dur - s), raw_end))
        if e - s > 58.0:
            e = min(dur, s + 55.0)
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
    return formatted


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

    dur = max(12.0, float(total_duration or 120.0))
    seg_len = min(48.0, max(10.0, dur / max(1, clip_count) * 0.9))

    while len(selected) < clip_count:
        idx = len(selected)
        step = dur / max(1, clip_count)
        start_s = min(max(0.0, dur - seg_len), idx * step)
        selected.append(
            {
                "start_sec": start_s,
                "text": f"Highlight #{idx + 1} from {video_title}",
                "score": 1,
            }
        )

    clips = []
    for idx, p in enumerate(selected[:clip_count], start=1):
        start_sec = max(0.0, float(p["start_sec"]) - (5.0 if dur > 40.0 else 0.0))
        if start_sec >= dur - 6.0:
            start_sec = max(0.0, dur - seg_len)
        end_sec = min(dur, start_sec + seg_len)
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
    provider: str = "gemini",
    model: str = "",
) -> dict:
    """Select top N viral clips + SEO metadata via Gemini, Groq, OpenRouter (auto-free), or local fallback."""
    key = (api_key or "").strip()
    prov = (provider or "gemini").strip().lower()
    if not key or not cues:
        return _local_fallback_clips(cues, video_title, streamer, game, clip_count, total_duration)

    transcript_text = compress_transcript_for_llm(cues)
    prompt = f"""You are an elite viral short-form editor for YouTube Shorts, TikTok, and Instagram Reels.
Analyze the following timestamped transcript from "{video_title}" (Streamer/Creator: {streamer}, Topic/Game: {game}, Total Duration: {int(total_duration)}s).

Pick the EXACT TOP {clip_count} non-overlapping, funniest, most shocking, or highest-retention moments (each 35 to 55 seconds long, or fitted inside Total Duration if shorter).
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

    if prov == "gemini":
        candidates = [model.strip()] if model.strip() else discover_gemini_models(key)[:5]
        for m in candidates:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={key}"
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
                if raw_clips:
                    formatted = _format_clips_list(raw_clips, clip_count, streamer, game, total_duration)
                    if formatted:
                        return {"engine": f"gemini:{m}", "clips": formatted}
            except Exception:
                continue

    elif prov in ("groq", "openrouter"):
        endpoint = (
            "https://api.groq.com/openai/v1/chat/completions"
            if prov == "groq"
            else "https://openrouter.ai/api/v1/chat/completions"
        )
        if model.strip():
            candidates = [model.strip()]
        elif prov == "openrouter":
            candidates = discover_openrouter_free_models(key)[:6]
        else:
            candidates = discover_groq_models(key)[:4]

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        if prov == "openrouter":
            headers["HTTP-Referer"] = "https://github.com/pasha804/clipforge-autopublisher"
            headers["X-Title"] = "ClipForge Studio"
        for m in candidates:
            payload = {
                "model": m,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.4,
            }
            if prov == "groq":
                payload["response_format"] = {"type": "json_object"}
            try:
                resp = httpx.post(endpoint, headers=headers, json=payload, timeout=45.0)
                if resp.status_code != 200:
                    continue
                text_out = resp.json()["choices"][0]["message"]["content"]
                parsed = _extract_json_payload(text_out)
                raw_clips = parsed.get("clips", []) if isinstance(parsed, dict) else parsed
                if raw_clips:
                    formatted = _format_clips_list(raw_clips, clip_count, streamer, game, total_duration)
                    if formatted:
                        return {"engine": f"{prov}:{m}", "clips": formatted}
            except Exception:
                continue

    return _local_fallback_clips(cues, video_title, streamer, game, clip_count, total_duration)
