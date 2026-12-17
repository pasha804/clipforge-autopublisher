"""Multi-key AI rotation & automatic quota failover pool (Gemini, OpenRouter, Groq)."""

import threading
import time

_COOLDOWN_LOCK = threading.Lock()
_KEY_COOLDOWNS: dict[str, float] = {}


def mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if len(k) <= 10:
        return "***" if k else ""
    return f"{k[:6]}...{k[-4:]}"


def mark_key_exhausted(api_key: str, cooldown_sec: int = 900) -> None:
    """Place a quota-exhausted (429/402/403) key into temporary cooldown so traffic auto-rotates."""
    k = (api_key or "").strip()
    if not k:
        return
    with _COOLDOWN_LOCK:
        _KEY_COOLDOWNS[k] = time.time() + max(60, cooldown_sec)


def clear_key_cooldown(api_key: str) -> None:
    k = (api_key or "").strip()
    with _COOLDOWN_LOCK:
        _KEY_COOLDOWNS.pop(k, None)


def get_key_cooldown_remaining(api_key: str) -> int:
    k = (api_key or "").strip()
    if not k:
        return 0
    with _COOLDOWN_LOCK:
        exp = _KEY_COOLDOWNS.get(k, 0.0)
        rem = int(exp - time.time())
        if rem <= 0 and k in _KEY_COOLDOWNS:
            _KEY_COOLDOWNS.pop(k, None)
            return 0
        return max(0, rem)


def build_ordered_key_pool(settings: dict) -> list[dict]:
    """Return ordered list of {provider, api_key, label, model} with active provider keys first, then backups."""
    active_prov = str(settings.get("ai_provider") or "gemini").strip().lower()
    pinned_model = str(settings.get("ai_model") or "").strip()

    raw_entries: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()

    def _add(prov: str, key: str, label: str = "", model: str = "") -> None:
        p = (prov or "gemini").strip().lower()
        k = (key or "").strip()
        if not k or (p, k) in seen_keys:
            return
        seen_keys.add((p, k))
        raw_entries.append(
            {
                "provider": p,
                "api_key": k,
                "label": label.strip() or f"{p.title()} Key #{len(raw_entries) + 1}",
                "model": (model or (pinned_model if p == active_prov else "")).strip(),
            }
        )

    # 1. Explicit multi-key list (ai_keys: [{provider, api_key, label, model}])
    for idx, item in enumerate(settings.get("ai_keys") or [], start=1):
        if isinstance(item, dict):
            _add(
                item.get("provider", active_prov),
                item.get("api_key", ""),
                item.get("label", f"{str(item.get('provider', active_prov)).title()} #{idx}"),
                item.get("model", ""),
            )

    # 2. Legacy single-key fields merged seamlessly (zero breaking changes!)
    legacy_map = [
        ("gemini", settings.get("gemini_api_key", ""), "Gemini Primary"),
        ("openrouter", settings.get("openrouter_api_key", ""), "OpenRouter Primary"),
        ("groq", settings.get("groq_api_key", ""), "Groq Primary"),
    ]
    for prov, key, lbl in legacy_map:
        _add(prov, key, lbl)

    # Sort: active provider keys first (preserving user priority order), then backup providers
    primary = [e for e in raw_entries if e["provider"] == active_prov]
    backups = [e for e in raw_entries if e["provider"] != active_prov]
    return primary + backups


def get_pool_status(settings: dict) -> list[dict]:
    """Return UI-safe masked status of all keys in the failover pool."""
    out = []
    for idx, item in enumerate(build_ordered_key_pool(settings), start=1):
        rem = get_key_cooldown_remaining(item["api_key"])
        out.append(
            {
                "slot": idx,
                "provider": item["provider"],
                "label": item["label"],
                "masked_key": mask_api_key(item["api_key"]),
                "status": "cooldown" if rem > 0 else "ready",
                "cooldown_sec": rem,
            }
        )
    return out
