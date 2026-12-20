"""Externalized Playwright UI selectors with optional remote JSON refresh."""

import json
from pathlib import Path
import httpx


DEFAULT_SELECTORS_PATH = Path(__file__).resolve().parents[1] / "config" / "selectors.json"


def load_selectors_config(remote_url: str = "", cache_path: Path | None = None) -> dict:
    """Load default Playwright selectors, merging optional remote JSON overrides when available."""
    base = json.loads(DEFAULT_SELECTORS_PATH.read_text(encoding="utf-8"))
    if cache_path and cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict):
                base.update(cached)
        except Exception:
            pass

    if remote_url and remote_url.startswith(("http://", "https://")):
        try:
            resp = httpx.get(remote_url, timeout=6.0)
            if resp.status_code == 200:
                remote_data = resp.json()
                if isinstance(remote_data, dict):
                    base.update(remote_data)
                    if cache_path:
                        cache_path.parent.mkdir(parents=True, exist_ok=True)
                        cache_path.write_text(json.dumps(remote_data, indent=2), encoding="utf-8")
        except Exception:
            pass
    return base


def get_selectors(platform: str, remote_url: str = "", cache_path: Path | None = None) -> dict:
    """Return selector dictionary for a single social platform."""
    cfg = load_selectors_config(remote_url=remote_url, cache_path=cache_path)
    return cfg.get(platform, {})


def find_adaptive_element(page, selectors: list[str], role_text_fallbacks: list[tuple[str, str]] | None = None, timeout_ms: int = 1500):
    """Self-healing selector lookup inspired by Scrapling adaptive element tracking (zero anti-bot bypass)."""
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.is_visible(timeout=timeout_ms):
                return loc
        except Exception:
            continue
    for role, name in role_text_fallbacks or []:
        try:
            loc = page.get_by_role(role, name=name).first
            if loc.is_visible(timeout=timeout_ms):
                return loc
        except Exception:
            continue
    return None
