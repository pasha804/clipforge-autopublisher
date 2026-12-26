"""Convert Hindi (Devanagari) and Urdu (Arabic) speech cues into clean Roman Urdu while preserving English."""

import json
import re
import time
import httpx

from clipforge.ai.gemini_analyzer import (
    discover_gemini_models,
    discover_groq_models,
    discover_openrouter_free_models,
)


_INDIC_OR_URDU_RE = re.compile(
    r"[\u0900-\u097F\u0980-\u09FF\u0A00-\u0A7F\u0A80-\u0AFF\u0B00-\u0B7F"
    r"\u0B80-\u0BFF\u0C00-\u0C7F\u0C80-\u0CFF\u0D00-\u0D7F\u0D80-\u0DFF"
    r"\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF]"
)

# Deterministic offline Devanagari -> Roman Urdu fallback maps
_DEV_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o",
}
_DEV_MATRAS = {
    "ा": "a", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ँ": "n",
    "ं": "n", "ः": "h", "्": "",
}
_DEV_CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "w", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h",
    "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "r",
    "ढ़": "rh", "फ़": "f", "य़": "y",
}
_TAMIL_MAP = {
    "அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ee", "உ": "u", "ஊ": "oo",
    "எ": "e", "ஏ": "ae", "ஐ": "ai", "ஒ": "o", "ஓ": "oo", "ஔ": "au",
    "க": "k", "ங": "ng", "ச": "ch", "ஞ": "nj", "ட": "t", "ண": "n",
    "த": "th", "ந": "n", "ப": "p", "ம": "m", "ய": "y", "ர": "r",
    "ல": "l", "வ": "v", "ழ": "zh", "ள": "l", "ற": "r", "ன": "n",
    "ஜ": "j", "ஷ": "sh", "ஸ": "s", "ஹ": "h",
    "ா": "aa", "ி": "i", "ீ": "ee", "ு": "u", "ூ": "oo", "ெ": "e",
    "ே": "ae", "ை": "ai", "ொ": "o", "ோ": "oo", "ௌ": "au", "்": "",
}
_URDU_MAP = {
    "ا": "a", "آ": "aa", "ب": "b", "پ": "p", "ت": "t", "ٹ": "t", "ث": "s",
    "ج": "j", "چ": "ch", "ح": "h", "خ": "kh", "د": "d", "ڈ": "d", "ذ": "z",
    "ر": "r", "ڑ": "r", "ز": "z", "ژ": "zh", "س": "s", "ش": "sh", "ص": "s",
    "ض": "z", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f", "ق": "q",
    "ک": "k", "گ": "g", "ل": "l", "م": "m", "ن": "n", "ں": "n", "و": "o",
    "ہ": "h", "ھ": "h", "ء": "", "ی": "y", "ے": "e", "ئ": "i", "ؤ": "o",
    "۔": ".", "،": ",", "؟": "?",
}


def has_non_latin_indic_urdu(text: str) -> bool:
    """Return True if text contains Hindi Devanagari or Urdu/Arabic script."""
    return bool(_INDIC_OR_URDU_RE.search(text or ""))


def offline_transliterate_to_roman(text: str) -> str:
    """Zero-dependency offline fallback converting Devanagari/Urdu script to clean Latin Roman Urdu."""
    if not has_non_latin_indic_urdu(text):
        return text

    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        # Check 2-char nukta consonant (e.g. ज़, फ़, क़)
        if i + 1 < n and (ch + text[i + 1]) in _DEV_CONS:
            cons = _DEV_CONS[ch + text[i + 1]]
            i += 2
            nxt = text[i] if i < n else ""
            if nxt in _DEV_MATRAS:
                out.append(cons + _DEV_MATRAS[nxt])
                i += 1
            elif nxt in _DEV_CONS or nxt in _DEV_VOWELS:
                out.append(cons + "a")
            else:
                out.append(cons)
            continue

        if ch in _DEV_CONS:
            cons = _DEV_CONS[ch]
            i += 1
            nxt = text[i] if i < n else ""
            if nxt in _DEV_MATRAS:
                out.append(cons + _DEV_MATRAS[nxt])
                i += 1
            elif nxt in _DEV_CONS or nxt in _DEV_VOWELS:
                out.append(cons + "a")
            else:
                out.append(cons)
            continue

        if ch in _DEV_VOWELS:
            out.append(_DEV_VOWELS[ch])
        elif ch in _DEV_MATRAS:
            out.append(_DEV_MATRAS[ch])
        elif ch in _URDU_MAP:
            out.append(_URDU_MAP[ch])
        elif ch in _TAMIL_MAP:
            out.append(_TAMIL_MAP[ch])
        elif ch == "।":
            out.append(".")
        elif ch == "़":
            pass
        elif _INDIC_OR_URDU_RE.match(ch):
            # Fallback using Unicode character name so NO tofu box glyph ever slips through
            import unicodedata
            uname = unicodedata.name(ch, "").lower()
            parts = uname.split()
            if parts and parts[-1].isalpha() and len(parts[-1]) <= 4 and "sign" not in uname and "virama" not in uname:
                out.append(parts[-1])
        else:
            out.append(ch)
        i += 1

    cleaned = re.sub(r"\s+", " ", "".join(out)).strip()
    return cleaned


def _extract_indexed_map(raw: str, expected_len: int) -> list[str | None] | None:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    parsed = json.loads(cleaned)
    if isinstance(parsed, dict) and isinstance(parsed.get("lines"), list):
        arr = [str(x).strip() for x in parsed["lines"]]
        return [arr[i] if i < len(arr) else None for i in range(expected_len)]
    if isinstance(parsed, dict):
        # Support {"1": "...", "2": "..."} or {"items": {"1": "..."}}
        src = parsed.get("items") if isinstance(parsed.get("items"), dict) else parsed
        out: list[str | None] = []
        hits = 0
        for i in range(1, expected_len + 1):
            val = src.get(str(i))
            if val is not None and str(val).strip():
                out.append(str(val).strip())
                hits += 1
            else:
                out.append(None)
        if hits > 0:
            return out
    if isinstance(parsed, list):
        arr = [str(x).strip() for x in parsed]
        return [arr[i] if i < len(arr) else None for i in range(expected_len)]
    return None


def _romanize_batch_via_ai(
    lines: list[str],
    api_key: str,
    provider: str = "gemini",
    model: str = "",
    deadline_ts: float | None = None,
) -> list[str | None] | None:
    key = (api_key or "").strip()
    prov = (provider or "gemini").strip().lower()
    if not key or not lines:
        return None
    if deadline_ts is not None and time.monotonic() >= deadline_ts:
        return None

    numbered = "\n".join(f'"{idx + 1}": "{line}"' for idx, line in enumerate(lines))
    prompt = f"""Convert each Hindi/Urdu caption line below into natural, clean Pakistani/Indian ROMAN URDU (English Latin letters A-Z ONLY).
RULES:
- Keep ALL English technical/common words in exact clean English spelling (e.g. balance, values, Java, memory, RAM, variable, data types, double, float, int, DSA, AI, LeetCode, student).
- Convert Hindi/Urdu words into smooth natural Roman Urdu (e.g. "हम बड़ी वैल्यूज का इस्तेमाल किया" -> "Hum bari values ka istemal kiya", "दिमाग में एक ही सवाल घूम रहा है" -> "dimagh mein ek hi sawaal ghoom raha hai").
- NEVER output any Devanagari or Urdu/Arabic script characters.
- Return STRICT JSON object mapping each string index "1" through "{len(lines)}" to its Roman Urdu string.

Input JSON:
{{
{numbered}
}}
"""

    if prov == "gemini":
        candidates = [model.strip()] if model.strip() else discover_gemini_models(key)[:2]
        for m in candidates:
            if deadline_ts is not None and time.monotonic() >= deadline_ts:
                break
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
            }
            try:
                resp = httpx.post(url, json=payload, timeout=12.0)
                if resp.status_code != 200:
                    continue
                txt = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                mapped = _extract_indexed_map(txt, len(lines))
                if mapped:
                    return mapped
            except Exception:
                continue

    elif prov in ("groq", "openrouter"):
        endpoint = (
            "https://api.groq.com/openai/v1/chat/completions"
            if prov == "groq"
            else "https://openrouter.ai/api/v1/chat/completions"
        )
        candidates = (
            [model.strip()]
            if model.strip()
            else (discover_openrouter_free_models(key)[:2] if prov == "openrouter" else discover_groq_models(key)[:2])
        )
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        if prov == "openrouter":
            headers["HTTP-Referer"] = "https://github.com/pasha804/clipforge-autopublisher"
            headers["X-Title"] = "ClipForge Studio"
        for m in candidates:
            if deadline_ts is not None and time.monotonic() >= deadline_ts:
                break
            payload = {"model": m, "messages": [{"role": "user", "content": prompt}], "temperature": 0.1}
            if prov == "groq":
                payload["response_format"] = {"type": "json_object"}
            try:
                resp = httpx.post(endpoint, headers=headers, json=payload, timeout=12.0)
                if resp.status_code != 200:
                    continue
                txt = resp.json()["choices"][0]["message"]["content"]
                mapped = _extract_indexed_map(txt, len(lines))
                if mapped:
                    return mapped
            except Exception:
                continue
    return None


def _romanize_lines_via_ai(
    lines: list[str],
    api_key: str,
    provider: str = "gemini",
    model: str = "",
    progress_cb=None,
    max_wait_sec: float = 20.0,
) -> list[str | None] | None:
    """Process captions with a HARD wall-clock daemon timeout so slow free APIs NEVER stall 6 minutes!"""
    if not lines or not (api_key or "").strip():
        return None
    import threading

    batch_size = 60
    max_ai_batches = 4
    deadline_ts = time.monotonic() + max_wait_sec
    total_batches = (len(lines) + batch_size - 1) // batch_size
    merged: list[str | None] = []
    any_hit = False
    consecutive_fails = 0
    for b_idx, start in enumerate(range(0, len(lines), batch_size), start=1):
        chunk = lines[start : start + batch_size]
        pct = min(99.0, ((b_idx - 1) / max(1, total_batches)) * 100.0)
        remaining = deadline_ts - time.monotonic()
        if b_idx > max_ai_batches or consecutive_fails >= 1 or remaining <= 0.25:
            if progress_cb:
                progress_cb(pct, f"Finishing Roman Urdu offline ({b_idx}/{total_batches})...")
            merged.extend([None] * len(chunk))
            continue
        if progress_cb:
            progress_cb(pct, f"Converting Urdu/Hindi -> Roman Urdu ({b_idx}/{total_batches} batches · {pct:.0f}%)")

        box: dict = {"res": None}

        def _worker(_c=chunk, _dl=deadline_ts):
            try:
                box["res"] = _romanize_batch_via_ai(_c, api_key=api_key, provider=provider, model=model, deadline_ts=_dl)
            except Exception:
                box["res"] = None

        th = threading.Thread(target=_worker, daemon=True)
        th.start()
        th.join(timeout=max(0.1, remaining))
        res = box["res"] if not th.is_alive() else None
        if res:
            any_hit = True
            consecutive_fails = 0
            merged.extend(res)
        else:
            consecutive_fails += 1
            merged.extend([None] * len(chunk))
    if progress_cb:
        progress_cb(100.0, f"Roman Urdu ready ({len(lines)} lines)")
    return merged if any_hit else None


def romanize_cues_if_needed(
    sliced_cues: list[dict],
    api_key: str = "",
    provider: str = "gemini",
    model: str = "",
    progress_cb=None,
) -> list[dict]:
    """Convert any Hindi/Urdu cues to natural Roman Urdu while leaving English cues untouched."""
    if not sliced_cues:
        return sliced_cues

    indic_indices = [idx for idx, c in enumerate(sliced_cues) if has_non_latin_indic_urdu(str(c.get("text", "")))]
    if not indic_indices:
        # Pure English transcript — keep 100% untouched!
        return sliced_cues

    texts_to_convert = [str(sliced_cues[i]["text"]) for i in indic_indices]
    converted = _romanize_lines_via_ai(
        texts_to_convert,
        api_key=api_key,
        provider=provider,
        model=model,
        progress_cb=progress_cb,
    )

    out = [dict(c) for c in sliced_cues]
    for pos, orig_idx in enumerate(indic_indices):
        if converted and pos < len(converted) and converted[pos]:
            cand = converted[pos]
            # Guarantee zero leftover Devanagari/Urdu script even if LLM echoed a word
            out[orig_idx]["text"] = offline_transliterate_to_roman(cand) if has_non_latin_indic_urdu(cand) else cand
        else:
            out[orig_idx]["text"] = offline_transliterate_to_roman(str(out[orig_idx]["text"]))
    return out


def ensure_roman_urdu_text(text: str) -> str:
    """Guarantee zero Hindi/Urdu/Tamil/Indic glyphs remain (keeps English 100% untouched)."""
    raw = str(text or "")
    if not raw or not has_non_latin_indic_urdu(raw):
        return raw
    converted = offline_transliterate_to_roman(raw)
    # Collapse awkward extra spaces introduced around dropped vowel marks
    return re.sub(r"[ \t]{2,}", " ", converted).strip()


def ensure_roman_urdu_plan(
    plan: dict,
    api_key: str = "",
    provider: str = "gemini",
    model: str = "",
    language_mode: str = "auto",
) -> dict:
    """Convert ALL clip metadata fields (header, hook, title, description, captions, hashtags) to Roman Urdu."""
    if not plan or language_mode == "english":
        return plan
    fields = (
        "header_top",
        "header_main",
        "hook",
        "reason",
        "youtube_title",
        "youtube_description",
        "tiktok_caption",
        "instagram_caption",
        "part_label",
    )
    out = dict(plan)
    dirty_fields = [f for f in fields if has_non_latin_indic_urdu(str(out.get(f, "")))]
    if not dirty_fields:
        return out

    # Use AI batch translation first for natural Roman Urdu phrasing when an API key is available
    ai_mapped: list[str | None] | None = None
    if (api_key or "").strip():
        try:
            ai_mapped = _romanize_lines_via_ai(
                [str(out.get(f, "")) for f in dirty_fields],
                api_key=api_key,
                provider=provider,
                model=model,
            )
        except Exception:
            ai_mapped = None

    for idx, f in enumerate(dirty_fields):
        if ai_mapped and idx < len(ai_mapped) and ai_mapped[idx]:
            val = str(ai_mapped[idx])
            out[f] = ensure_roman_urdu_text(val) if has_non_latin_indic_urdu(val) else val
        else:
            out[f] = ensure_roman_urdu_text(str(out.get(f, "")))

    # Strip any stray non-ASCII script inside #hashtags (replace spaces/symbols cleanly)
    for f in ("youtube_title", "youtube_description", "tiktok_caption", "instagram_caption"):
        if f in out and out[f]:
            out[f] = ensure_roman_urdu_text(str(out[f]))
    # Ensure header_main stays punchy and strictly ASCII-safe for Pillow display fonts
    if out.get("header_main"):
        out["header_main"] = ensure_roman_urdu_text(str(out["header_main"]))[:38]
    if out.get("header_top"):
        out["header_top"] = ensure_roman_urdu_text(str(out["header_top"]))[:48]
    return out
