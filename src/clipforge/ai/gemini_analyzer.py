"""Multi-provider BYOK AI engine (Gemini, Groq, OpenRouter) with live free-model auto-discovery."""

import json
import re
import time
import httpx

from clipforge.ai.key_pool import get_key_cooldown_remaining, mark_key_exhausted
from clipforge.discovery.subtitle_peaks import find_peak_moments
from clipforge.discovery.transcriber import deduplicate_vtt_cues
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


_MODEL_CACHE: dict[str, tuple[float, list[str]]] = {}
_MODEL_CACHE_TTL_SEC = 600.0
_FAST_HTTP_TIMEOUT = httpx.Timeout(connect=6.0, read=10.0, write=6.0, pool=6.0)


def _get_cached_models(cache_key: str) -> list[str] | None:
    entry = _MODEL_CACHE.get(cache_key)
    if entry and (time.monotonic() - entry[0]) < _MODEL_CACHE_TTL_SEC:
        return list(entry[1])
    return None


def _set_cached_models(cache_key: str, models: list[str]) -> list[str]:
    _MODEL_CACHE[cache_key] = (time.monotonic(), list(models))
    return models


def discover_gemini_models(api_key: str) -> list[str]:
    """Query Google AI Studio /v1beta/models (cached 10m) so newly issued keys pick active Flash models."""
    key = (api_key or "").strip()
    if not key:
        return list(GEMINI_MODELS)
    ck = f"gemini:{key[-8:]}"
    cached = _get_cached_models(ck)
    if cached:
        return cached
    try:
        resp = httpx.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={key}",
            timeout=_FAST_HTTP_TIMEOUT,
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

        ordered = []
        for pref in GEMINI_MODELS:
            if pref in usable and pref not in ordered:
                ordered.append(pref)
        for name in sorted(usable, reverse=True):
            if "flash" in name.lower() and name not in ordered:
                ordered.append(name)
        return _set_cached_models(ck, ordered[:12] or list(GEMINI_MODELS))
    except Exception:
        return list(GEMINI_MODELS)


def discover_openrouter_free_models(api_key: str = "") -> list[str]:
    """Fetch currently live :free text models directly from OpenRouter (cached 10m, fast timeout)."""
    key = (api_key or "").strip()
    ck = f"openrouter:{key[-8:] if key else 'anon'}"
    cached = _get_cached_models(ck)
    if cached:
        return cached
    headers = {}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        resp = httpx.get("https://openrouter.ai/api/v1/models", headers=headers, timeout=_FAST_HTTP_TIMEOUT)
        if resp.status_code != 200:
            return list(OPENROUTER_MODELS)
        items = resp.json().get("data", [])
        free_ids = []
        for item in items:
            mid = str(item.get("id", "")).strip()
            pricing = item.get("pricing") or {}
            is_zero = str(pricing.get("prompt", "")) in ("0", "0.0") and str(pricing.get("completion", "")) in ("0", "0.0")
            if mid and (mid.endswith(":free") or is_zero):
                if not any(bad in mid.lower() for bad in ("vision-only", "image", "audio", "embed", "lyria", "tts", "whisper", "rerank", "moderation")):
                    free_ids.append(mid)

        if not free_ids:
            return list(OPENROUTER_MODELS)

        priority_keywords = ("llama-3.3", "gemini", "qwen", "deepseek", "mistral", "gemma")
        ranked = ["openrouter/free"]
        for kw in priority_keywords:
            for mid in free_ids:
                if kw in mid.lower() and mid not in ranked:
                    ranked.append(mid)
        for mid in free_ids:
            if mid not in ranked:
                ranked.append(mid)
        return _set_cached_models(ck, ranked[:15])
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


def compress_transcript_for_llm(cues: list[dict], max_chars: int = 28000) -> str:
    """Deduplicate rolling VTT cues and cover the ENTIRE video timeline cleanly inside 1 LLM call."""
    clean_cues = deduplicate_vtt_cues(cues)
    if not clean_cues:
        return ""

    # Group consecutive cues into ~6-second sentence blocks so the whole 45-60 min video fits clearly
    blocks: list[tuple[int, str]] = []
    buf_start: int | None = None
    buf_parts: list[str] = []
    for c in clean_cues:
        sec = int(float(c.get("start_sec", 0)))
        if buf_start is None:
            buf_start = sec
        if sec - buf_start >= 6 and buf_parts:
            blocks.append((buf_start, " ".join(buf_parts)))
            buf_start = sec
            buf_parts = [c["text"]]
        else:
            buf_parts.append(c["text"])
    if buf_start is not None and buf_parts:
        blocks.append((buf_start, " ".join(buf_parts)))

    # Format every block; if still over budget, sample evenly across the ENTIRE video (never truncate at minute 10!)
    lines = []
    for sec, txt in blocks:
        h, rem = divmod(sec, 3600)
        m, s = divmod(rem, 60)
        lines.append(f"[{h:02d}:{m:02d}:{s:02d}] {txt}")

    joined = "\n".join(lines)
    if len(joined) <= max_chars:
        return joined

    ratio = len(joined) / max_chars
    step = max(2, int(ratio) + 1)
    sampled = [lines[i] for i in range(0, len(lines), step)]
    out_lines = []
    total_len = 0
    for line in sampled:
        if total_len + len(line) + 1 > max_chars:
            break
        out_lines.append(line)
        total_len += len(line) + 1
    return "\n".join(out_lines)


def _snap_to_sentence_boundaries(
    start_sec: float,
    end_sec: float,
    dedup_cues: list[dict],
    total_duration: float,
) -> tuple[float, float]:
    """Snap AI-chosen timestamps to exact utterance start/end boundaries so speakers aren't cut mid-word."""
    if not dedup_cues:
        return round(start_sec, 1), round(end_sec, 1)

    best_start = start_sec
    min_s_diff = 5.0
    for c in dedup_cues:
        diff = abs(c["start_sec"] - start_sec)
        if diff < min_s_diff:
            min_s_diff = diff
            best_start = c["start_sec"]

    best_end = end_sec
    min_e_diff = 6.0
    for c in dedup_cues:
        if c["end_sec"] <= best_start + 18.0:
            continue
        diff = abs(c["end_sec"] - end_sec)
        if diff < min_e_diff:
            min_e_diff = diff
            best_end = c["end_sec"]

    best_end = min(total_duration, max(best_start + 20.0, best_end))
    if best_end - best_start > 58.0:
        best_end = min(total_duration, best_start + 55.0)
    return round(best_start, 1), round(best_end, 1)


def _extract_json_payload(raw_text: str) -> dict | list:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start_idx = cleaned.find("{")
    if start_idx > 0 and cleaned.endswith("}"):
        cleaned = cleaned[start_idx:]
    return json.loads(cleaned)


def _fmt_hms(sec: float) -> str:
    total = max(0, int(sec))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _format_clips_list(
    raw_clips: list,
    clip_count: int,
    streamer: str,
    game: str,
    total_duration: float,
    dedup_cues: list[dict] | None = None,
    category: str = "gaming",
) -> list[dict]:
    dur = max(10.0, float(total_duration or 120.0))
    formatted = []
    for idx, item in enumerate(raw_clips[:clip_count], start=1):
        s = max(0.0, min(dur - min(25.0, dur * 0.8), float(item.get("start_sec", 0))))
        raw_end = float(item.get("end_sec", s + min(48.0, dur)))
        e = min(dur, max(s + min(22.0, dur - s), raw_end))
        if e - s > 58.0:
            e = min(dur, s + 55.0)
        if dedup_cues:
            s, e = _snap_to_sentence_boundaries(s, e, dedup_cues, dur)
        hook = str(item.get("hook", "Wait for the ending!")).strip()
        reason = str(item.get("reason", "High-retention viral arc selected by AI")).strip()
        fallback_pack = generate_seo_pack(streamer=streamer, game=game, hook=hook, category=category, reason=reason)
        raw_score = item.get("viral_score", 92 - idx * 2)
        try:
            viral_score = max(50, min(99, int(float(raw_score))))
        except Exception:
            viral_score = max(75, 94 - idx * 2)

        # Guarantee rich, substantial SEO descriptions (auto-enrich if model returned a weak 1-liner!)
        yt_desc = str(item.get("youtube_description") or "").strip()
        if len(yt_desc) < 260:
            yt_desc = fallback_pack["youtube_description"]
        tt_cap = str(item.get("tiktok_caption") or "").strip()
        if len(tt_cap) < 140:
            tt_cap = fallback_pack["tiktok_caption"]
        ig_cap = str(item.get("instagram_caption") or "").strip()
        if len(ig_cap) < 140:
            ig_cap = fallback_pack["instagram_caption"]

        formatted.append(
            {
                "clip_index": idx,
                "start_sec": round(s, 1),
                "end_sec": round(e, 1),
                "start_hms": _fmt_hms(s),
                "end_hms": _fmt_hms(e),
                "duration_sec": round(e - s, 1),
                "viral_score": viral_score,
                "hook": hook,
                "header_top": f"{streamer.upper()} · {game.upper()}",
                "header_main": str(item.get("header_main") or hook[:32]).upper(),
                "reason": reason,
                "youtube_title": str(item.get("youtube_title") or fallback_pack["youtube_title"])[:100],
                "youtube_description": yt_desc,
                "tiktok_caption": tt_cap,
                "instagram_caption": ig_cap,
            }
        )
    formatted.sort(key=lambda c: c.get("viral_score", 0), reverse=True)
    for new_i, c in enumerate(formatted, start=1):
        c["clip_index"] = new_i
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
                "start_hms": _fmt_hms(start_sec),
                "end_hms": _fmt_hms(end_sec),
                "duration_sec": round(end_sec - start_sec, 1),
                "viral_score": max(72, 90 - idx * 3),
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
    chapters: list[dict] | None = None,
    heatmap: list[dict] | None = None,
    category: str = "gaming",
    key_pool: list[dict] | None = None,
    progress_cb=None,
) -> dict:
    """Select top N viral clips + rich SEO metadata with automatic multi-key rotation & failover."""
    entries: list[dict] = []
    if key_pool:
        entries = [e for e in key_pool if str(e.get("api_key", "")).strip()]
    if not entries and (api_key or "").strip():
        entries = [{"provider": (provider or "gemini").strip().lower(), "api_key": api_key.strip(), "label": "Primary Key", "model": model}]
    if not entries or not cues:
        return _local_fallback_clips(cues, video_title, streamer, game, clip_count, total_duration)

    dedup_cues = deduplicate_vtt_cues(cues)
    transcript_text = compress_transcript_for_llm(dedup_cues, max_chars=18000)

    extra_signals = []
    if chapters:
        ch_lines = [f"- [{int(ch.get('start_time', 0))}s] {ch.get('title', '')}" for ch in chapters[:15]]
        extra_signals.append("Video Chapters:\n" + "\n".join(ch_lines))
    if heatmap:
        top_heat = sorted(heatmap, key=lambda h: float(h.get("value", 0)), reverse=True)[:8]
        hm_lines = [f"- {int(h.get('start_time', 0))}s (viewer replay peak {float(h.get('value', 0)):.2f})" for h in top_heat]
        extra_signals.append("YouTube Most-Replayed Viewer Peaks:\n" + "\n".join(hm_lines))
    signals_block = ("\n\n" + "\n\n".join(extra_signals)) if extra_signals else ""

    prompt = f"""You are a top 1% viral YouTube Shorts & TikTok retention editor and SEO strategist.
Analyze the FULL timestamped transcript from "{video_title}" (Creator: {streamer}, Topic: {game}, Category: {category}, Total Duration: {int(total_duration)}s).{signals_block}

STRICT MULTI-ROLE CLIPPING, AUDIENCE PANEL & SEO RULES:
1. Role [Moment Picker]: Pick the EXACT TOP {clip_count} highest-retention, self-contained moments across the ENTIRE video (each 35 to 55 seconds long). NEVER cut mid-sentence!
2. Role [MiroFish Audience Panel]: Mentally score every hook from 4 viewer personas (Fast Scroller, Topic Fan, Commenter, Critic) and include the combined "viral_score" (70-99) and concise "reason".
3. Role [Platform Copywriter]: Write DIFFERENT native voices per platform:
   - "youtube_title": Searchable curiosity title under 95 chars #Shorts
   - "youtube_description": 550–900 characters (2-sentence summary + 3 bullet highlights + question CTA + subscribe CTA + 10+ hashtags).
   - "tiktok_caption": 220–380 characters (punchy Gen-Z hook + relatable line + comment-bait question + #fyp #viral + niche tags).
   - "instagram_caption": 220–380 characters (clean takeaway + "Save / Send to a friend" CTA + hashtags).
4. Keep "header_main" punchy (3–5 words MAX).
5. STRICT LANGUAGE RULE: If the source video is English, write ALL fields in English. If the source video is Hindi, Urdu, Tamil, Punjabi, Bengali, or Hinglish, write ALL fields ("hook", "header_main", "youtube_title", "youtube_description", "tiktok_caption", "instagram_caption", hashtags) in NATURAL ROMAN URDU using ONLY ASCII Latin letters — NEVER Devanagari, Urdu/Arabic, or Tamil script!

Return STRICT JSON ONLY with this structure:
{{
  "clips": [
    {{
      "start_sec": 480,
      "end_sec": 532,
      "viral_score": 96,
      "hook": "Short punchy viral hook sentence (max 8 words)",
      "header_main": "3-5 WORD SHORT BANNER",
      "reason": "Why viewers watch this full clip till the end",
      "youtube_title": "Catchy SEO title under 95 chars #Shorts",
      "youtube_description": "Rich multi-paragraph 600+ char SEO description with bullets, CTA, and 10+ hashtags",
      "tiktok_caption": "Rich 250+ char TikTok caption with hook, CTA question, and #fyp #viral + niche hashtags",
      "instagram_caption": "Rich 250+ char Reels caption with hook, share CTA, and hashtags"
    }}
  ]
}}

Transcript:
{transcript_text}
"""

    # Prefer ready keys first; still fall back to cooled-down keys if all keys are in cooldown
    ready_entries = [e for e in entries if get_key_cooldown_remaining(e["api_key"]) == 0]
    ordered_attempts = ready_entries + [e for e in entries if e not in ready_entries]

    # Strict total wall-clock budget prevents free-tier routers (e.g. OpenRouter) from hanging 3+ minutes!
    deadline = time.monotonic() + 28.0
    fail_reasons: list[str] = []

    for entry in ordered_attempts:
        if time.monotonic() >= deadline:
            fail_reasons.append("total AI budget (28s) exceeded")
            break
        prov = str(entry.get("provider") or "gemini").strip().lower()
        key = str(entry.get("api_key") or "").strip()
        lbl = str(entry.get("label") or prov.title())
        pinned = str(entry.get("model") or "").strip()
        if not key:
            continue

        if prov == "gemini":
            candidates = [pinned] if pinned else discover_gemini_models(key)[:2]
            quota_hit = False
            for m in candidates:
                rem = deadline - time.monotonic()
                if rem <= 1.5:
                    break
                if progress_cb:
                    progress_cb(f"AI selecting viral clips via gemini:{m} ({lbl})...")
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={key}"
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
                }
                try:
                    resp = httpx.post(url, json=payload, timeout=min(14.0, rem))
                    if resp.status_code in (402, 429):
                        if progress_cb:
                            progress_cb(f"Quota hit on {lbl} ({resp.status_code}) — rotating to next key...")
                        fail_reasons.append(f"{lbl}: HTTP {resp.status_code} quota")
                        quota_hit = True
                        break
                    if resp.status_code != 200:
                        fail_reasons.append(f"gemini:{m}: HTTP {resp.status_code}")
                        continue
                    data = resp.json()
                    text_out = data["candidates"][0]["content"]["parts"][0]["text"]
                    parsed = _extract_json_payload(text_out)
                    raw_clips = parsed.get("clips", []) if isinstance(parsed, dict) else parsed
                    if raw_clips:
                        formatted = _format_clips_list(
                            raw_clips, clip_count, streamer, game, total_duration, dedup_cues=dedup_cues, category=category
                        )
                        if formatted:
                            return {
                                "engine": f"gemini:{m} ({lbl})",
                                "provider": "gemini",
                                "key_label": lbl,
                                "fallback_reason": "",
                                "clips": formatted,
                            }
                except Exception as exc:
                    fail_reasons.append(f"gemini:{m}: {type(exc).__name__}")
                    if progress_cb:
                        progress_cb(f"Model gemini:{m} slow/error ({type(exc).__name__}) — trying next...")
                    continue
            if quota_hit:
                mark_key_exhausted(key)

        elif prov in ("groq", "openrouter"):
            endpoint = (
                "https://api.groq.com/openai/v1/chat/completions"
                if prov == "groq"
                else "https://openrouter.ai/api/v1/chat/completions"
            )
            if pinned:
                candidates = [pinned]
            elif prov == "openrouter":
                candidates = discover_openrouter_free_models(key)[:2]
            else:
                candidates = discover_groq_models(key)[:2]

            headers = {
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            }
            if prov == "openrouter":
                headers["HTTP-Referer"] = "https://github.com/pasha804/clipforge-autopublisher"
                headers["X-Title"] = "ClipForge Studio"

            quota_hit = False
            for m in candidates:
                rem = deadline - time.monotonic()
                if rem <= 1.5:
                    break
                if progress_cb:
                    progress_cb(f"AI selecting viral clips via {prov}:{m} ({lbl})...")
                payload = {
                    "model": m,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.3,
                }
                if prov == "groq":
                    payload["response_format"] = {"type": "json_object"}
                try:
                    resp = httpx.post(endpoint, headers=headers, json=payload, timeout=httpx.Timeout(connect=6.0, read=min(10.0, rem), write=6.0, pool=6.0))
                    if resp.status_code in (402, 429):
                        if progress_cb:
                            progress_cb(f"Quota hit on {lbl} ({resp.status_code}) — rotating to next key...")
                        fail_reasons.append(f"{lbl}: HTTP {resp.status_code} quota")
                        quota_hit = True
                        break
                    if resp.status_code != 200:
                        fail_reasons.append(f"{prov}:{m}: HTTP {resp.status_code}")
                        continue
                    choices = resp.json().get("choices") or []
                    msg_obj = (choices[0].get("message") or {}) if choices else {}
                    text_out = str(msg_obj.get("content") or "").strip()
                    if not text_out:
                        fail_reasons.append(f"{prov}:{m}: empty content")
                        continue
                    parsed = _extract_json_payload(text_out)
                    raw_clips = parsed.get("clips", []) if isinstance(parsed, dict) else parsed
                    if raw_clips:
                        formatted = _format_clips_list(
                            raw_clips, clip_count, streamer, game, total_duration, dedup_cues=dedup_cues, category=category
                        )
                        if formatted:
                            return {
                                "engine": f"{prov}:{m} ({lbl})",
                                "provider": prov,
                                "key_label": lbl,
                                "fallback_reason": "",
                                "clips": formatted,
                            }
                except Exception as exc:
                    fail_reasons.append(f"{prov}:{m}: {type(exc).__name__}")
                    if progress_cb:
                        progress_cb(f"Model {prov}:{m} slow/error ({type(exc).__name__}) — trying next...")
                    continue
            if quota_hit:
                mark_key_exhausted(key)

    res = _local_fallback_clips(cues, video_title, streamer, game, clip_count, total_duration)
    res["fallback_reason"] = "; ".join(fail_reasons[:3]) if fail_reasons else "No active AI response within 28s"
    return res
