"""Lightweight outgoing JSON webhook emitter for n8n, Telegram, Slack, Discord & Zapier pipelines."""

from datetime import datetime, timezone
import threading
import httpx


def emit_webhook_event(webhook_url: str, event_name: str, payload: dict) -> bool:
    """POST a clean JSON event to an optional user webhook URL without ever blocking the main pipeline."""
    url = (webhook_url or "").strip()
    if not url or not url.startswith(("http://", "https://")):
        return False

    body = {
        "source": "clipforge-studio",
        "event": event_name,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data": payload,
    }

    def _send():
        try:
            httpx.post(url, json=body, timeout=6.0)
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()
    return True
