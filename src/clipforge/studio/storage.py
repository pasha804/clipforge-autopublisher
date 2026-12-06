"""Persistent JSON storage for ClipForge Studio settings, accounts, and clip library."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import threading


_LOCK = threading.Lock()


def get_app_base_dir() -> Path:
    """Resolve installation root cleanly in both PyInstaller .exe and source mode."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


class StudioStorage:
    """Manages local ClipForgeData settings, sessions, and clips library."""

    def __init__(self, data_root: Path | str | None = None):
        base = Path(data_root) if data_root else (get_app_base_dir() / "ClipForgeData")
        self.data_root = base.resolve()
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.settings_file = self.data_root / "settings.json"
        self.library_file = self.data_root / "library.json"
        self.default_clips_dir = self.data_root / "clips"
        self.default_sessions_dir = self.data_root / "sessions"
        self.default_clips_dir.mkdir(parents=True, exist_ok=True)
        self.default_sessions_dir.mkdir(parents=True, exist_ok=True)

    def load_settings(self) -> dict:
        defaults = {
            "gemini_api_key": "",
            "storage_dir": str(self.default_clips_dir),
            "sessions_dir": str(self.default_sessions_dir),
            "auto_upload_first_clip": True,
            "auto_upload_platforms": ["youtube", "tiktok", "instagram"],
            "browser_channel": "auto",
            "default_handle": "@thebestinuniverse",
        }
        if not self.settings_file.exists():
            self.save_settings(defaults)
            return defaults
        try:
            stored = json.loads(self.settings_file.read_text(encoding="utf-8"))
            merged = {**defaults, **stored}
            Path(merged["storage_dir"]).mkdir(parents=True, exist_ok=True)
            Path(merged["sessions_dir"]).mkdir(parents=True, exist_ok=True)
            return merged
        except Exception:
            return defaults

    def save_settings(self, settings: dict) -> dict:
        with _LOCK:
            current = {}
            if self.settings_file.exists():
                try:
                    current = json.loads(self.settings_file.read_text(encoding="utf-8"))
                except Exception:
                    pass
            updated = {**current, **settings}
            if updated.get("storage_dir"):
                Path(updated["storage_dir"]).mkdir(parents=True, exist_ok=True)
            if updated.get("sessions_dir"):
                Path(updated["sessions_dir"]).mkdir(parents=True, exist_ok=True)
            self.settings_file.write_text(json.dumps(updated, indent=2), encoding="utf-8")
            return updated

    def list_clips(self) -> list[dict]:
        if not self.library_file.exists():
            return []
        try:
            data = json.loads(self.library_file.read_text(encoding="utf-8"))
            return list(reversed(data))
        except Exception:
            return []

    def get_clip(self, clip_id: str) -> dict | None:
        for item in self.list_clips():
            if item.get("id") == clip_id:
                return item
        return None

    def upsert_clip(self, clip_record: dict) -> dict:
        with _LOCK:
            items = []
            if self.library_file.exists():
                try:
                    items = json.loads(self.library_file.read_text(encoding="utf-8"))
                except Exception:
                    items = []
            replaced = False
            for idx, existing in enumerate(items):
                if existing.get("id") == clip_record.get("id"):
                    items[idx] = clip_record
                    replaced = True
                    break
            if not replaced:
                items.append(clip_record)
            self.library_file.write_text(json.dumps(items, indent=2), encoding="utf-8")
            return clip_record

    def record_upload_result(self, clip_id: str, platform: str, success: bool, detail: str = "") -> dict | None:
        clip = self.get_clip(clip_id)
        if not clip:
            return None
        uploads = clip.setdefault("uploads", {})
        uploads[platform] = {
            "status": "uploaded" if success else "failed",
            "message": "This clip has been uploaded" if success else detail,
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }
        any_uploaded = any(u.get("status") == "uploaded" for u in uploads.values())
        clip["uploaded"] = any_uploaded
        clip["upload_banner"] = "This clip has been uploaded" if any_uploaded else "Not uploaded yet"
        return self.upsert_clip(clip)
