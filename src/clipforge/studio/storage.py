"""Persistent storage for ClipForge Studio settings, license, sessions, clips, and daily queue."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import threading


_LOCK = threading.Lock()


def _atomic_write_json(path: Path, payload) -> None:
    """Write JSON atomically (.tmp -> flush -> fsync -> os.replace) so crashes never corrupt state files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    data = json.dumps(payload, indent=2, ensure_ascii=False)
    try:
        with tmp_path.open("w", encoding="utf-8") as fh:
            fh.write(data)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def get_app_base_dir() -> Path:
    """Resolve installation root cleanly in both PyInstaller .exe and source mode."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def resolve_default_data_root() -> Path:
    """Resolve permanent user-writable AppData root so upgrades/Program Files never wipe sessions."""
    env_override = os.environ.get("CLIPFORGE_DATA_DIR", "").strip()
    if env_override:
        return Path(env_override).resolve()

    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return (Path(local_app) / "ClipForgeStudio").resolve()
    return (Path.home() / ".clipforge_studio").resolve()


class StudioStorage:
    """Manages persistent ClipForgeData settings, license, sessions, clip library, and schedule queue."""

    def __init__(self, data_root: Path | str | None = None):
        explicit_root = data_root is not None or bool(os.environ.get("CLIPFORGE_DATA_DIR", "").strip())
        base = Path(data_root) if data_root else resolve_default_data_root()
        self.data_root = base.resolve()
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.settings_file = self.data_root / "settings.json"
        self.library_file = self.data_root / "library.json"
        self.license_file = self.data_root / "license.json"
        self.schedule_file = self.data_root / "schedule_queue.json"
        self.jobs_history_file = self.data_root / "jobs_history.json"
        self.queue_media_dir = self.data_root / "scheduled_media"

        if explicit_root:
            self.default_clips_dir = self.data_root / "clips"
        else:
            docs_dir = Path.home() / "Documents"
            self.default_clips_dir = (docs_dir / "ClipForge Clips") if docs_dir.exists() else (self.data_root / "clips")

        self.default_sessions_dir = self.data_root / "sessions"
        self.default_clips_dir.mkdir(parents=True, exist_ok=True)
        self.default_sessions_dir.mkdir(parents=True, exist_ok=True)
        self.queue_media_dir.mkdir(parents=True, exist_ok=True)

        if not explicit_root:
            self._migrate_legacy_sessions()

    def _migrate_legacy_sessions(self) -> None:
        """Preserve any v2.0 portable ClipForgeData sessions when moving to persistent AppData."""
        legacy_sessions = get_app_base_dir() / "ClipForgeData" / "sessions"
        if not legacy_sessions.exists():
            return
        try:
            for item in legacy_sessions.iterdir():
                dest = self.default_sessions_dir / item.name
                if not dest.exists():
                    if item.is_dir():
                        shutil.copytree(item, dest, dirs_exist_ok=True)
                    else:
                        shutil.copy2(item, dest)
        except Exception:
            pass

    def load_settings(self) -> dict:
        defaults = {
            "ai_provider": "gemini",
            "ai_model": "",
            "ai_keys": [],
            "gemini_api_key": "",
            "groq_api_key": "",
            "openrouter_api_key": "",
            "storage_dir": str(self.default_clips_dir),
            "sessions_dir": str(self.default_sessions_dir),
            "auto_upload_first_clip": True,
            "auto_upload_platforms": ["youtube", "tiktok", "instagram", "facebook"],
            "silent_background_uploads": True,
            "exact_voice_sync": True,
            "daily_slots": ["17:00", "19:00"],
            "posts_per_day": 2,
            "caption_language_mode": "auto",
            "webhook_url": "",
            "meta_page_id": "",
            "meta_ig_user_id": "",
            "meta_access_token": "",
            "launch_at_startup": False,
            "remote_selectors_url": "",
            "roman_urdu_captions": True,
            "browser_channel": "auto",
            "default_handle": "@thebestinuniverse",
            "onboarding_completed": False,
        }
        if not self.settings_file.exists():
            self.save_settings(defaults)
            return defaults
        try:
            stored = json.loads(self.settings_file.read_text(encoding="utf-8"))
            merged = {**defaults}
            for k, v in (stored or {}).items():
                # Guard against legacy null fields overwriting clean schema defaults
                if v is None and k in defaults and defaults[k] is not None:
                    continue
                merged[k] = v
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
            _atomic_write_json(self.settings_file, updated)
            return updated

    def load_license(self) -> dict:
        if not self.license_file.exists():
            return {}
        try:
            return json.loads(self.license_file.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save_license(self, payload: dict) -> dict:
        with _LOCK:
            _atomic_write_json(self.license_file, payload)
            return payload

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
            _atomic_write_json(self.library_file, items)
            return clip_record

    def delete_clip(self, clip_id: str) -> bool:
        with _LOCK:
            if not self.library_file.exists():
                return False
            try:
                items = json.loads(self.library_file.read_text(encoding="utf-8"))
            except Exception:
                return False
            kept = [c for c in items if c.get("id") != clip_id]
            if len(kept) == len(items):
                return False
            _atomic_write_json(self.library_file, kept)
            return True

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

    def list_scheduled_posts(self) -> list[dict]:
        if not self.schedule_file.exists():
            return []
        try:
            items = json.loads(self.schedule_file.read_text(encoding="utf-8"))
            return sorted(items, key=lambda p: p.get("scheduled_at", ""))
        except Exception:
            return []

    def get_scheduled_post(self, post_id: str) -> dict | None:
        for item in self.list_scheduled_posts():
            if item.get("id") == post_id:
                return item
        return None

    def upsert_scheduled_post(self, post_record: dict) -> dict:
        with _LOCK:
            items = []
            if self.schedule_file.exists():
                try:
                    items = json.loads(self.schedule_file.read_text(encoding="utf-8"))
                except Exception:
                    items = []
            replaced = False
            for idx, existing in enumerate(items):
                if existing.get("id") == post_record.get("id"):
                    items[idx] = post_record
                    replaced = True
                    break
            if not replaced:
                items.append(post_record)
            _atomic_write_json(self.schedule_file, items)
            return post_record

    def delete_scheduled_post(self, post_id: str) -> bool:
        with _LOCK:
            if not self.schedule_file.exists():
                return False
            try:
                items = json.loads(self.schedule_file.read_text(encoding="utf-8"))
            except Exception:
                return False
            filtered = [p for p in items if p.get("id") != post_id]
            if len(filtered) == len(items):
                return False
            _atomic_write_json(self.schedule_file, filtered)
            return True

    def list_job_history(self, limit: int = 30) -> list[dict]:
        if not self.jobs_history_file.exists():
            return []
        try:
            items = json.loads(self.jobs_history_file.read_text(encoding="utf-8"))
            return list(reversed(items))[:limit]
        except Exception:
            return []

    def append_job_history(self, job_record: dict, keep: int = 30) -> None:
        with _LOCK:
            items: list[dict] = []
            if self.jobs_history_file.exists():
                try:
                    items = json.loads(self.jobs_history_file.read_text(encoding="utf-8"))
                except Exception:
                    items = []
            jid = job_record.get("id")
            items = [j for j in items if j.get("id") != jid]
            items.append(dict(job_record))
            if len(items) > keep:
                items = items[-keep:]
            _atomic_write_json(self.jobs_history_file, items)
