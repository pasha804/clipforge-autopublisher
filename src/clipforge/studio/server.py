"""FastAPI backend server for ClipForge Studio v2.1 Desktop & Commercial Suite."""

from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import sys
import threading
import uuid
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from clipforge import __version__ as APP_VERSION
from clipforge.ai.gemini_analyzer import (
    PROVIDER_META,
    discover_provider_models,
    verify_ai_api_key,
    verify_gemini_api_key,
)
from clipforge.ai.key_pool import build_ordered_key_pool, get_pool_status
from clipforge.discovery.transcriber import parse_srt_text_to_cues
from clipforge.editor.preview_gen import generate_all_previews
from clipforge.editor.renderer import render_vertical_clip
from clipforge.editor.templates import list_templates
from clipforge.publisher.meta_graph import verify_meta_token
from clipforge.publisher.session_manager import (
    PLATFORMS,
    connect_account,
    disconnect_account,
    get_account_metadata,
    is_platform_connected,
    verify_platform_session,
)
from clipforge.studio.licensing import get_machine_fingerprint, verify_license_key
from clipforge.studio.pipeline_runner import JobManager, publish_clip_to_platforms
from clipforge.studio.scheduler_worker import SchedulerWorker, assign_next_daily_slot
from clipforge.studio.storage import StudioStorage, get_app_base_dir


class SettingsPayload(BaseModel):
    ai_provider: str = "gemini"
    ai_model: str = ""
    ai_keys: list[dict] = []
    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    storage_dir: str = ""
    auto_upload_first_clip: bool = True
    auto_upload_platforms: list[str] = ["youtube", "tiktok", "instagram", "facebook"]
    silent_background_uploads: bool = True
    exact_voice_sync: bool = True
    daily_slots: list[str] = ["17:00", "19:00"]
    posts_per_day: int = 2
    caption_language_mode: str = "auto"
    webhook_url: str = ""
    meta_page_id: str = ""
    meta_ig_user_id: str = ""
    meta_access_token: str = ""
    launch_at_startup: bool = False
    remote_selectors_url: str = ""
    roman_urdu_captions: bool = True
    browser_channel: str = "auto"
    onboarding_completed: bool = False


class GeminiTestPayload(BaseModel):
    api_key: str


class AITestPayload(BaseModel):
    provider: str = "gemini"
    api_key: str
    model: str = ""


class LicenseActivatePayload(BaseModel):
    license_key: str


class AnalyzePayload(BaseModel):
    source_url: str
    clip_count: int = 6
    streamer: str = "Creator"
    game: str = "Highlights"
    category: str = "gaming"


class JobStartPayload(BaseModel):
    source_url: str
    template_id: str = "split_stack"
    clip_count: int = 3
    streamer: str = "Creator"
    game: str = "Highlights"
    category: str = "gaming"
    preset_name: str = ""
    auto_upload_first: bool = True
    auto_schedule_rest: bool = False
    trim_silence: bool = False
    selected_plans: list[dict] | None = None
    scan_id: str = ""
    mode: str = "clips"
    part_count: int = 0
    part_duration_sec: float = 0.0
    caption_language_mode: str = "auto"
    bg_music_path: str = ""
    bg_music_volume: float = 0.12
    mute_original_audio: bool = False
    posts_per_day: int = 0
    save_as_draft: bool = False


class DraftUpdatePayload(BaseModel):
    youtube_title: str = ""
    youtube_description: str = ""
    tiktok_caption: str = ""
    instagram_caption: str = ""
    srt_text: str = ""
    reburn: bool = False


class MetaTestPayload(BaseModel):
    access_token: str
    page_id: str = ""
    ig_user_id: str = ""


class PublishPayload(BaseModel):
    platforms: list[str] = ["youtube", "tiktok"]


class ClipSchedulePayload(BaseModel):
    platforms: list[str] = ["youtube", "tiktok"]
    schedule_mode: str = "daily_slot"
    scheduled_at: str = ""


class ScheduleCreatePayload(BaseModel):
    media_path: str
    caption: str = ""
    platforms: list[str] = ["facebook", "tiktok", "instagram"]
    schedule_mode: str = "daily_slot"
    scheduled_at: str = ""


class ScheduleUpdatePayload(BaseModel):
    scheduled_at: str = ""
    platforms: list[str] | None = None
    caption: str | None = None


def _sync_windows_startup(enabled: bool) -> bool:
    """Register or remove ClipForge Studio from HKCU Windows Startup (minimized to tray)."""
    if os.name != "nt":
        return False
    try:
        import winreg  # type: ignore

        run_key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key_path, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                if getattr(sys, "frozen", False):
                    cmd = f'"{Path(sys.executable).resolve()}" --minimized'
                else:
                    cmd = f'"{sys.executable}" -m clipforge.desktop_entry --minimized'
                winreg.SetValueEx(key, "ClipForgeStudio", 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, "ClipForgeStudio")
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


def create_app(data_root: Path | str | None = None, start_scheduler: bool = True) -> FastAPI:
    app = FastAPI(title="ClipForge Studio", version=APP_VERSION)
    storage = StudioStorage(data_root=data_root)
    job_mgr = JobManager(storage=storage)
    scheduler = SchedulerWorker(storage=storage)

    if start_scheduler and os.environ.get("CLIPFORGE_DISABLE_SCHEDULER", "") != "1":
        scheduler.start()

    base_dir = get_app_base_dir()
    previews_dir = base_dir / "assets" / "template_previews"
    if not previews_dir.exists() or len(list(previews_dir.glob("*.png"))) < len(list_templates()):
        previews_dir = storage.data_root / "template_previews"
        generate_all_previews(previews_dir)

    app.mount("/previews", StaticFiles(directory=str(previews_dir)), name="previews")
    brand_dir = base_dir / "assets" / "brand"
    if not brand_dir.exists():
        brand_dir = Path(__file__).resolve().parents[3] / "assets" / "brand"
    if brand_dir.exists():
        app.mount("/brand", StaticFiles(directory=str(brand_dir)), name="brand")
    ui_dir = Path(__file__).resolve().parents[1] / "ui"
    if ui_dir.exists():
        app.mount("/ui", StaticFiles(directory=str(ui_dir)), name="ui")
    ui_file = ui_dir / "index.html"

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        ico = brand_dir / "clipforge_icon.ico"
        if ico.exists():
            return FileResponse(str(ico), media_type="image/x-icon")
        return HTMLResponse("", status_code=204)

    @app.get("/", response_class=HTMLResponse)
    def index():
        if ui_file.exists():
            return HTMLResponse(ui_file.read_text(encoding="utf-8"))
        return HTMLResponse("<h1>ClipForge Studio UI missing</h1>", status_code=404)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": APP_VERSION, "data_root": str(storage.data_root)}

    @app.get("/api/system/diagnostics")
    def api_system_diagnostics():
        from clipforge.discovery.transcriber import resolve_local_whisper_model

        settings = storage.load_settings()
        ffmpeg_ok = bool(shutil.which("ffmpeg"))
        ffprobe_ok = bool(shutil.which("ffprobe"))
        ytdlp_ok = bool(shutil.which("yt-dlp"))
        whisper_dir = resolve_local_whisper_model("tiny", download_root=storage.data_root / "models")
        vad_ok = False
        try:
            import faster_whisper
            vad_ok = (Path(faster_whisper.__file__).resolve().parent / "assets" / "silero_vad_v6.onnx").exists()
        except Exception:
            pass
        disk_free_gb = 0.0
        try:
            du = shutil.disk_usage(str(settings.get("storage_dir") or storage.data_root))
            disk_free_gb = round(du.free / (1024 ** 3), 2)
        except Exception:
            pass
        sess_root = Path(settings["sessions_dir"])
        accounts_health = {k: is_platform_connected(sess_root, k) for k in PLATFORMS}
        pool = build_ordered_key_pool(settings)
        return {
            "version": APP_VERSION,
            "data_root": str(storage.data_root),
            "storage_dir": settings.get("storage_dir", ""),
            "disk_free_gb": disk_free_gb,
            "ffmpeg": ffmpeg_ok,
            "ffprobe": ffprobe_ok,
            "yt_dlp": ytdlp_ok,
            "whisper_offline": whisper_dir is not None,
            "whisper_model_path": str(whisper_dir) if whisper_dir else "",
            "vad_onnx": vad_ok,
            "ai_provider": settings.get("ai_provider", "gemini"),
            "ai_keys_configured": len(pool),
            "accounts": accounts_health,
            "clips_count": len(storage.list_clips()),
            "queue_count": len(storage.list_scheduled_posts()),
        }

    @app.get("/api/jobs/history")
    def api_jobs_history():
        return {"history": storage.list_job_history(30)}

    @app.post("/api/jobs/{job_id}/cancel")
    def api_cancel_job(job_id: str):
        ok = job_mgr.cancel_job(job_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Running job not found")
        return {"cancelled": True, "job_id": job_id}

    # --- Commercial Licensing (Hard Gate!) ---
    def _require_valid_license() -> dict:
        machine_id = get_machine_fingerprint()
        saved = storage.load_license()
        saved_key = str(saved.get("license_key", "")).strip()
        if saved_key:
            ok, info = verify_license_key(saved_key, machine_id=machine_id)
            if ok:
                return info
            raise HTTPException(
                status_code=403,
                detail=f"License inactive: {info.get('reason', 'Invalid or expired key')} Send Machine-ID {machine_id} to seller to renew.",
            )
        raise HTTPException(
            status_code=403,
            detail=f"License key required to unlock ClipForge Studio. Send Machine-ID {machine_id} to seller to get your activation key.",
        )

    @app.get("/api/license/status")
    def api_license_status():
        machine_id = get_machine_fingerprint()
        saved = storage.load_license()
        saved_key = str(saved.get("license_key", "")).strip()
        if saved_key:
            ok, info = verify_license_key(saved_key, machine_id=machine_id)
            if ok:
                return {
                    "activated": True,
                    "machine_id": machine_id,
                    "tier": info["tier"],
                    "customer": info["customer"],
                    "expires_at": info.get("expires_at", "LIFETIME"),
                    "license_key_masked": f"{saved_key[:14]}...{saved_key[-4:]}",
                    "activated_at": saved.get("activated_at", ""),
                }
        return {
            "activated": False,
            "machine_id": machine_id,
            "tier": "TRIAL",
            "customer": "",
            "license_key_masked": "",
            "activated_at": "",
        }

    @app.post("/api/license/activate")
    def api_license_activate(payload: LicenseActivatePayload):
        machine_id = get_machine_fingerprint()
        ok, info = verify_license_key(payload.license_key, machine_id=machine_id)
        if not ok:
            raise HTTPException(status_code=400, detail=info.get("reason", "Invalid license key"))
        record = {
            "license_key": info["license_key"],
            "tier": info["tier"],
            "customer": info["customer"],
            "machine": info["machine"],
            "activated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }
        storage.save_license(record)
        return {
            "activated": True,
            "machine_id": machine_id,
            "tier": info["tier"],
            "customer": info["customer"],
            "expires_at": info.get("expires_at", "LIFETIME"),
            "message": info["reason"],
        }

    # --- Templates & Providers ---
    @app.get("/api/templates")
    def api_templates():
        items = []
        for t in list_templates():
            d = t.to_dict()
            d["preview_url"] = f"/previews/{t.id}.png?v=31"
            items.append(d)
        return {"templates": items}

    @app.get("/api/ai/keys/status")
    def api_ai_keys_status():
        settings = storage.load_settings()
        return {"keys": get_pool_status(settings), "active_provider": settings.get("ai_provider", "gemini")}

    @app.post("/api/ai/keys/test-all")
    def api_ai_keys_test_all():
        settings = storage.load_settings()
        pool = build_ordered_key_pool(settings)
        results = []
        for idx, item in enumerate(pool, start=1):
            ok, msg = verify_ai_api_key(item["provider"], item["api_key"], model=item["model"])
            results.append({"slot": idx, "provider": item["provider"], "label": item["label"], "ok": ok, "message": msg})
        return {"results": results, "total": len(results), "working": sum(1 for r in results if r["ok"])}

    @app.get("/api/ai/providers")
    def api_ai_providers():
        return {"providers": PROVIDER_META}

    @app.post("/api/ai/discover-models")
    def api_discover_models(payload: AITestPayload):
        models = discover_provider_models(payload.provider, payload.api_key)
        return {"provider": payload.provider, "models": models}

    @app.get("/api/settings")
    def api_get_settings():
        return storage.load_settings()

    @app.post("/api/settings")
    def api_save_settings(payload: SettingsPayload):
        data = payload.model_dump()
        if not data["storage_dir"]:
            data.pop("storage_dir")
        if data_root is None:
            _sync_windows_startup(bool(data.get("launch_at_startup", False)))
        return storage.save_settings(data)

    @app.post("/api/settings/test-gemini")
    def api_test_gemini(payload: GeminiTestPayload):
        ok, message = verify_gemini_api_key(payload.api_key)
        return {"ok": ok, "message": message}

    @app.post("/api/settings/test-ai")
    def api_test_ai(payload: AITestPayload):
        ok, message = verify_ai_api_key(payload.provider, payload.api_key, model=payload.model)
        return {"ok": ok, "message": message, "provider": payload.provider}

    @app.post("/api/settings/test-meta")
    def api_test_meta(payload: MetaTestPayload):
        ok, message = verify_meta_token(payload.access_token, payload.page_id, payload.ig_user_id)
        return {"ok": ok, "message": message}

    @app.post("/api/media/upload")
    async def api_upload_source_media(file: UploadFile = File(...)):
        ext = Path(file.filename or "upload.mp4").suffix.lower() or ".mp4"
        safe_dir = storage.data_root / "uploads"
        safe_dir.mkdir(parents=True, exist_ok=True)
        dest_name = f"media_{uuid.uuid4().hex[:10]}{ext}"
        dest_path = safe_dir / dest_name
        with dest_path.open("wb") as out_f:
            shutil.copyfileobj(file.file, out_f)
        kind = "audio" if ext in (".mp3", ".wav", ".m4a", ".aac", ".ogg") else "video"
        return {"path": str(dest_path.resolve()), "filename": file.filename or dest_name, "kind": kind}

    # --- Permanent Social Accounts (YouTube, TikTok, Instagram, Facebook) ---
    connect_states: dict[str, dict] = {}
    connect_lock = threading.Lock()

    def _set_connect_state(platform_key: str, state: str, detail: str) -> None:
        with connect_lock:
            connect_states[platform_key] = {
                "platform": platform_key,
                "state": state,
                "detail": detail,
                "updated_at": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
            }

    @app.get("/api/accounts")
    def api_accounts():
        settings = storage.load_settings()
        sess_root = Path(settings["sessions_dir"])
        out = []
        with connect_lock:
            snap = dict(connect_states)
        for key, meta in PLATFORMS.items():
            st = snap.get(key, {})
            auth_meta = get_account_metadata(sess_root, key)
            out.append(
                {
                    "id": key,
                    "name": meta["name"],
                    "connected": is_platform_connected(sess_root, key),
                    "session_path": str(sess_root / key),
                    "verified_at": auth_meta.get("verified_at", ""),
                    "engine": auth_meta.get("engine", ""),
                    "connect_state": st.get("state", "idle"),
                    "connect_detail": st.get("detail", ""),
                }
            )
        return {"accounts": out, "sessions_dir": str(sess_root)}

    @app.get("/api/accounts/connect-status/{platform_key}")
    def api_connect_status(platform_key: str):
        if platform_key not in PLATFORMS:
            raise HTTPException(status_code=400, detail="Unsupported platform")
        settings = storage.load_settings()
        sess_root = Path(settings["sessions_dir"])
        with connect_lock:
            st = dict(connect_states.get(platform_key, {"state": "idle", "detail": ""}))
        st["platform"] = platform_key
        st["connected"] = is_platform_connected(sess_root, platform_key)
        return st

    @app.post("/api/accounts/connect/{platform_key}")
    def api_connect_account(platform_key: str, reset: bool = False):
        if platform_key not in PLATFORMS:
            raise HTTPException(status_code=400, detail="Unsupported platform")
        with connect_lock:
            cur = connect_states.get(platform_key, {}).get("state", "idle")
            if cur in {"opening_browser", "waiting_for_login", "login_detected"}:
                return {
                    "started": False,
                    "platform": platform_key,
                    "state": cur,
                    "message": f"Browser is already open for {PLATFORMS[platform_key]['name']}. Finish signing in and close it.",
                }
        settings = storage.load_settings()
        _set_connect_state(
            platform_key,
            "opening_browser",
            f"Resetting & starting clean browser for {PLATFORMS[platform_key]['name']}..." if reset else f"Starting clean browser for {PLATFORMS[platform_key]['name']}...",
        )

        def _worker():
            try:
                connect_account(
                    settings["sessions_dir"],
                    platform_key,
                    settings.get("browser_channel", "auto"),
                    300,
                    status_cb=lambda s, d: _set_connect_state(platform_key, s, d),
                    reset_profile=reset,
                )
            except Exception as exc:
                _set_connect_state(platform_key, "error", f"Could not open browser: {exc}")

        threading.Thread(target=_worker, daemon=True).start()
        return {
            "started": True,
            "platform": platform_key,
            "state": "opening_browser",
            "message": f"Opening clean Chrome/Edge for {PLATFORMS[platform_key]['name']}. Sign in completely and wait for your dashboard to load, then close Chrome.",
        }

    @app.post("/api/accounts/verify/{platform_key}")
    def api_verify_account(platform_key: str):
        if platform_key not in PLATFORMS:
            raise HTTPException(status_code=400, detail="Unsupported platform")
        settings = storage.load_settings()
        ok, msg = verify_platform_session(
            settings["sessions_dir"],
            platform_key,
            browser_channel=settings.get("browser_channel", "auto"),
        )
        _set_connect_state(platform_key, "connected" if ok else "incomplete", msg)
        return {"ok": ok, "message": msg, "connected": is_platform_connected(settings["sessions_dir"], platform_key)}

    @app.post("/api/accounts/disconnect/{platform_key}")
    def api_disconnect_account(platform_key: str):
        if platform_key not in PLATFORMS:
            raise HTTPException(status_code=400, detail="Unsupported platform")
        settings = storage.load_settings()
        removed = disconnect_account(settings["sessions_dir"], platform_key)
        _set_connect_state(platform_key, "idle", "Disconnected.")
        return {"disconnected": True, "removed": removed, "platform": platform_key}

    # --- AI Viral Moment Scanner (Review Before Rendering) & Clipping Pipeline ---
    @app.post("/api/analyze")
    def api_analyze_candidates(payload: AnalyzePayload):
        _require_valid_license()
        try:
            result = job_mgr.analyze_source_candidates(
                source_url=payload.source_url.strip(),
                clip_count=max(1, min(6, payload.clip_count)),
                streamer=payload.streamer.strip() or "Creator",
                game=payload.game.strip() or "Highlights",
                category=payload.category.strip() or "gaming",
            )
            return result
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/jobs")
    def api_start_job(payload: JobStartPayload):
        _require_valid_license()
        job_id = job_mgr.start_pipeline_job(
            source_url=payload.source_url.strip(),
            template_id=payload.template_id,
            clip_count=max(1, min(6, payload.clip_count)),
            streamer=payload.streamer.strip() or "Creator",
            game=payload.game.strip() or "Highlights",
            preset_name=payload.preset_name.strip(),
            auto_upload_first=payload.auto_upload_first,
            selected_plans=payload.selected_plans,
            scan_id=payload.scan_id.strip(),
            trim_silence=payload.trim_silence,
            category=payload.category.strip() or "gaming",
            auto_schedule_rest=payload.auto_schedule_rest,
            mode=payload.mode.strip() or "clips",
            part_count=max(0, min(12, payload.part_count)),
            part_duration_sec=max(0.0, payload.part_duration_sec),
            caption_language_mode=payload.caption_language_mode.strip() or "auto",
            bg_music_path=payload.bg_music_path.strip(),
            bg_music_volume=payload.bg_music_volume,
            mute_original_audio=payload.mute_original_audio,
            posts_per_day=max(0, min(6, payload.posts_per_day)),
            save_as_draft=payload.save_as_draft,
        )
        return {"job_id": job_id}

    @app.get("/api/jobs")
    def api_list_jobs():
        return {"jobs": job_mgr.list_jobs()}

    @app.get("/api/jobs/{job_id}")
    def api_get_job(job_id: str):
        job = job_mgr.get_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        return job

    @app.get("/api/clips")
    def api_clips():
        clips = storage.list_clips()
        pending_by_clip: dict[str, str] = {}
        for p in storage.list_scheduled_posts():
            cid = p.get("clip_id")
            if cid and p.get("status") in ("pending", "running"):
                if cid not in pending_by_clip or p.get("scheduled_at", "") < pending_by_clip[cid]:
                    pending_by_clip[cid] = str(p.get("scheduled_at") or "")
        for c in clips:
            c["video_url"] = f"/api/clips/{c['id']}/video"
            c["thumbnail_url"] = f"/api/clips/{c['id']}/thumb"
            c["next_scheduled_at"] = pending_by_clip.get(c["id"], "")
        return {"clips": clips}

    @app.get("/api/clips/{clip_id}/video")
    def api_clip_video(clip_id: str):
        clip = storage.get_clip(clip_id)
        if not clip or not Path(clip["video_path"]).exists():
            raise HTTPException(status_code=404, detail="Clip video missing")
        return FileResponse(clip["video_path"], media_type="video/mp4")

    @app.get("/api/clips/{clip_id}/thumb")
    def api_clip_thumb(clip_id: str):
        clip = storage.get_clip(clip_id)
        if not clip or not Path(clip["thumbnail_path"]).exists():
            raise HTTPException(status_code=404, detail="Thumbnail missing")
        return FileResponse(clip["thumbnail_path"], media_type="image/jpeg")

    @app.get("/api/clips/{clip_id}/draft")
    def api_get_clip_draft(clip_id: str):
        clip = storage.get_clip(clip_id)
        if not clip:
            raise HTTPException(status_code=404, detail="Clip/Draft not found")
        srt_text = ""
        sp = Path(clip.get("srt_path") or "")
        if sp.exists():
            srt_text = sp.read_text(encoding="utf-8", errors="replace")
        return {
            "id": clip["id"],
            "youtube_title": clip.get("youtube_title") or clip.get("title") or "",
            "youtube_description": clip.get("youtube_description") or "",
            "tiktok_caption": clip.get("tiktok_caption") or "",
            "instagram_caption": clip.get("instagram_caption") or "",
            "srt_text": srt_text,
            "is_draft": bool(clip.get("is_draft", False)),
            "template_id": clip.get("template_id", "none"),
        }

    @app.post("/api/clips/{clip_id}/update-draft")
    def api_update_clip_draft(clip_id: str, payload: DraftUpdatePayload):
        _require_valid_license()
        clip = storage.get_clip(clip_id)
        if not clip:
            raise HTTPException(status_code=404, detail="Clip/Draft not found")
        if payload.youtube_title.strip():
            clip["youtube_title"] = payload.youtube_title.strip()[:98]
            clip["title"] = clip["youtube_title"]
        clip["youtube_description"] = payload.youtube_description.strip()
        clip["tiktok_caption"] = payload.tiktok_caption.strip()
        clip["instagram_caption"] = payload.instagram_caption.strip() or clip["tiktok_caption"]

        sp = Path(clip.get("srt_path") or "")
        if payload.srt_text is not None and sp:
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(payload.srt_text, encoding="utf-8")

        if payload.reburn:
            raw_src = Path(clip.get("source_raw_path") or "")
            out_mp4 = Path(clip.get("video_path") or "")
            if not raw_src.exists() or not out_mp4:
                raise HTTPException(status_code=400, detail="Original source clip file not available for re-burn.")
            cues = parse_srt_text_to_cues(payload.srt_text)
            render_vertical_clip(
                input_video=raw_src,
                output_video=out_mp4,
                header_top=clip.get("part_label") or "",
                header_main=(clip.get("hook") or clip.get("title") or "")[:36],
                template_id=clip.get("template_id", "none"),
                subtitles=cues,
                bg_music_path=clip.get("bg_music_path") or None,
                bg_music_volume=float(clip.get("bg_music_volume") or 0.12),
            )
            clip["transcript_preview"] = " ".join(c.text for c in cues[:8])
        saved = storage.upsert_clip(clip)
        return {"clip": saved, "reburned": bool(payload.reburn)}

    @app.post("/api/clips/{clip_id}/publish")
    def api_publish_clip(clip_id: str, payload: PublishPayload):
        _require_valid_license()
        clip = storage.get_clip(clip_id)
        if not clip:
            raise HTTPException(status_code=404, detail="Clip not found")
        res = publish_clip_to_platforms(storage, clip_id, payload.platforms)
        updated = storage.get_clip(clip_id)
        return {"results": res, "clip": updated}

    @app.post("/api/clips/{clip_id}/retry-failed")
    def api_retry_failed_clip(clip_id: str):
        _require_valid_license()
        clip = storage.get_clip(clip_id)
        if not clip:
            raise HTTPException(status_code=404, detail="Clip not found")
        uploads = clip.get("uploads") or {}
        failed = [p for p, info in uploads.items() if info.get("status") != "uploaded" and p in PLATFORMS]
        if not failed:
            return {"results": {}, "clip": clip, "message": "No failed platforms to retry."}
        res = publish_clip_to_platforms(storage, clip_id, failed)
        return {"results": res, "retried": failed, "clip": storage.get_clip(clip_id)}

    @app.get("/api/clips/{clip_id}/proofs")
    def api_list_clip_proofs(clip_id: str):
        clip = storage.get_clip(clip_id)
        if not clip:
            raise HTTPException(status_code=404, detail="Clip not found")
        vid = Path(clip.get("video_path") or "")
        if not vid.parent.exists():
            return {"proofs": []}
        stem = vid.stem
        out = []
        for cand in sorted(vid.parent.glob("*.png")):
            if cand.stem.startswith(stem) or cand.name in ("yt_debug_fail.png", "tiktok_debug_fail.png"):
                out.append({"name": cand.name, "url": f"/api/clips/{clip_id}/proof/{cand.name}"})
        return {"proofs": out}

    @app.get("/api/clips/{clip_id}/proof/{filename}")
    def api_get_clip_proof(clip_id: str, filename: str):
        clip = storage.get_clip(clip_id)
        if not clip:
            raise HTTPException(status_code=404, detail="Clip not found")
        safe_name = Path(filename).name
        if not safe_name.lower().endswith(".png"):
            raise HTTPException(status_code=400, detail="Only PNG proof files are allowed")
        vid = Path(clip.get("video_path") or "")
        target = (vid.parent / safe_name).resolve()
        if not target.exists() or target.parent != vid.parent.resolve():
            raise HTTPException(status_code=404, detail="Proof screenshot not found")
        return FileResponse(str(target), media_type="image/png")

    @app.delete("/api/clips/{clip_id}")
    def api_delete_clip(clip_id: str):
        if not storage.delete_clip(clip_id):
            raise HTTPException(status_code=404, detail="Clip not found")
        return {"deleted": True, "clip_id": clip_id}

    @app.post("/api/clips/{clip_id}/schedule")
    def api_schedule_clip(clip_id: str, payload: ClipSchedulePayload):
        _require_valid_license()
        clip = storage.get_clip(clip_id)
        if not clip:
            raise HTTPException(status_code=404, detail="Clip not found")
        valid_plats = [p for p in payload.platforms if p in PLATFORMS]
        if not valid_plats:
            raise HTTPException(status_code=400, detail="Select at least one platform.")
        settings = storage.load_settings()
        existing = storage.list_scheduled_posts()
        if payload.schedule_mode == "custom" and payload.scheduled_at.strip():
            scheduled_at = payload.scheduled_at.strip()[:16]
        else:
            scheduled_at = assign_next_daily_slot(settings.get("daily_slots", ["17:00", "19:00"]), existing)

        record = {
            "id": f"sched_{uuid.uuid4().hex[:8]}",
            "clip_id": clip_id,
            "media_path": str(Path(clip["video_path"]).resolve()),
            "media_name": Path(clip["video_path"]).name,
            "media_type": "video",
            "caption": clip.get("tiktok_caption") or clip.get("title") or "",
            "youtube_title": clip.get("youtube_title") or clip.get("title") or "",
            "youtube_description": clip.get("youtube_description") or "",
            "platforms": valid_plats,
            "schedule_mode": payload.schedule_mode,
            "scheduled_at": scheduled_at,
            "status": "pending",
            "results": {},
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        saved = storage.upsert_scheduled_post(record)
        return {"post": saved}

    # --- Basic Daily Post Queue & Auto-Scheduler (Facebook, TikTok, Instagram, YouTube) ---
    @app.get("/api/schedule")
    def api_list_schedule():
        settings = storage.load_settings()
        posts = storage.list_scheduled_posts()
        now_dt = datetime.now()
        overdue = 0
        pending = 0
        partial = 0
        posted = 0
        for p in posts:
            st = p.get("status", "pending")
            if st == "posted":
                posted += 1
            elif st in ("partial", "failed"):
                partial += 1
            elif st == "pending":
                pending += 1
                try:
                    dt = datetime.strptime(str(p.get("scheduled_at", ""))[:16], "%Y-%m-%dT%H:%M")
                    if dt <= now_dt:
                        overdue += 1
                except ValueError:
                    pass
        return {
            "posts": posts,
            "daily_slots": settings.get("daily_slots", ["17:00", "19:00"]),
            "launch_at_startup": bool(settings.get("launch_at_startup", False)),
            "scheduler_running": bool(scheduler._thread and scheduler._thread.is_alive()),
            "counts": {
                "overdue": overdue,
                "pending": pending,
                "partial": partial,
                "posted": posted,
            },
        }

    @app.put("/api/schedule/{post_id}")
    def api_update_scheduled_post(post_id: str, payload: ScheduleUpdatePayload):
        _require_valid_license()
        post = storage.get_scheduled_post(post_id)
        if not post:
            raise HTTPException(status_code=404, detail="Scheduled post not found")
        if payload.scheduled_at.strip():
            post["scheduled_at"] = payload.scheduled_at.strip()[:16]
            post["schedule_mode"] = "custom"
            if post.get("status") in ("failed", "pending", "partial"):
                # Reset to pending when user explicitly picks a new future time
                post["status"] = "pending"
        if payload.platforms is not None:
            valid_plats = [p for p in payload.platforms if p in PLATFORMS]
            if not valid_plats:
                raise HTTPException(status_code=400, detail="Select at least one platform.")
            post["platforms"] = valid_plats
        if payload.caption is not None:
            post["caption"] = payload.caption.strip()
        saved = storage.upsert_scheduled_post(post)
        return {"post": saved}

    @app.post("/api/schedule/upload-media")
    async def api_upload_schedule_media(file: UploadFile = File(...)):
        ext = Path(file.filename or "post.mp4").suffix.lower() or ".mp4"
        dest_name = f"post_{uuid.uuid4().hex[:10]}{ext}"
        dest_path = storage.queue_media_dir / dest_name
        with dest_path.open("wb") as out_f:
            shutil.copyfileobj(file.file, out_f)
        media_type = "image" if ext in (".jpg", ".jpeg", ".png", ".webp") else "video"
        return {
            "media_path": str(dest_path),
            "filename": file.filename or dest_name,
            "media_type": media_type,
        }

    @app.post("/api/schedule")
    def api_create_scheduled_post(payload: ScheduleCreatePayload):
        _require_valid_license()
        media = Path(payload.media_path.strip())
        if not media.exists():
            raise HTTPException(status_code=400, detail=f"Media file not found: {media}")
        valid_plats = [p for p in payload.platforms if p in PLATFORMS]
        if not valid_plats:
            raise HTTPException(status_code=400, detail="Select at least one platform (Facebook, TikTok, Instagram, YouTube).")

        settings = storage.load_settings()
        existing = storage.list_scheduled_posts()
        if payload.schedule_mode == "custom" and payload.scheduled_at.strip():
            scheduled_at = payload.scheduled_at.strip()[:16]
        else:
            scheduled_at = assign_next_daily_slot(settings.get("daily_slots", ["17:00", "19:00"]), existing)

        ext = media.suffix.lower()
        media_type = "image" if ext in (".jpg", ".jpeg", ".png", ".webp") else "video"
        record = {
            "id": f"sched_{uuid.uuid4().hex[:8]}",
            "media_path": str(media.resolve()),
            "media_name": media.name,
            "media_type": media_type,
            "caption": payload.caption.strip(),
            "platforms": valid_plats,
            "schedule_mode": payload.schedule_mode,
            "scheduled_at": scheduled_at,
            "status": "pending",
            "results": {},
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        saved = storage.upsert_scheduled_post(record)
        return {"post": saved}

    @app.post("/api/schedule/{post_id}/run-now")
    def api_run_scheduled_post_now(post_id: str):
        _require_valid_license()
        post = storage.get_scheduled_post(post_id)
        if not post:
            raise HTTPException(status_code=404, detail="Scheduled post not found")
        threading.Thread(target=scheduler.publish_post_item, args=(post,), daemon=True).start()
        return {"started": True, "post_id": post_id}

    @app.post("/api/schedule/{post_id}/retry-failed")
    def api_retry_failed_scheduled_post(post_id: str):
        _require_valid_license()
        post = storage.get_scheduled_post(post_id)
        if not post:
            raise HTTPException(status_code=404, detail="Scheduled post not found")
        threading.Thread(target=scheduler.publish_post_item, args=(post, True), daemon=True).start()
        return {"started": True, "only_failed": True, "post_id": post_id}

    @app.delete("/api/schedule/{post_id}")
    def api_delete_scheduled_post(post_id: str):
        deleted = storage.delete_scheduled_post(post_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Scheduled post not found")
        return {"deleted": True, "post_id": post_id}

    return app
