"""FastAPI backend server for ClipForge Studio Desktop Application."""

from pathlib import Path
import threading
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from clipforge.ai.gemini_analyzer import verify_gemini_api_key
from clipforge.editor.preview_gen import generate_all_previews
from clipforge.editor.templates import list_templates
from clipforge.publisher.session_manager import PLATFORMS, connect_account, is_platform_connected
from clipforge.studio.pipeline_runner import JobManager, publish_clip_to_platforms
from clipforge.studio.storage import StudioStorage, get_app_base_dir


class SettingsPayload(BaseModel):
    gemini_api_key: str = ""
    storage_dir: str = ""
    auto_upload_first_clip: bool = True
    auto_upload_platforms: list[str] = ["youtube", "tiktok", "instagram"]
    browser_channel: str = "auto"


class GeminiTestPayload(BaseModel):
    api_key: str


class JobStartPayload(BaseModel):
    source_url: str
    template_id: str = "split_stack"
    clip_count: int = 3
    streamer: str = "Creator"
    game: str = "Highlights"
    preset_name: str = ""
    auto_upload_first: bool = True


class PublishPayload(BaseModel):
    platforms: list[str] = ["youtube", "tiktok"]


def create_app(data_root: Path | str | None = None) -> FastAPI:
    app = FastAPI(title="ClipForge Studio", version="2.0.0")
    storage = StudioStorage(data_root=data_root)
    job_mgr = JobManager(storage=storage)

    base_dir = get_app_base_dir()
    previews_dir = base_dir / "assets" / "template_previews"
    if not previews_dir.exists() or len(list(previews_dir.glob("*.png"))) < 7:
        previews_dir = storage.data_root / "template_previews"
        generate_all_previews(previews_dir)

    app.mount("/previews", StaticFiles(directory=str(previews_dir)), name="previews")

    ui_file = Path(__file__).resolve().parents[1] / "ui" / "index.html"

    @app.get("/", response_class=HTMLResponse)
    def index():
        if ui_file.exists():
            return HTMLResponse(ui_file.read_text(encoding="utf-8"))
        return HTMLResponse("<h1>ClipForge Studio UI missing</h1>", status_code=404)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": "2.0.0"}

    @app.get("/api/templates")
    def api_templates():
        items = []
        for t in list_templates():
            d = t.to_dict()
            d["preview_url"] = f"/previews/{t.id}.png"
            items.append(d)
        return {"templates": items}

    @app.get("/api/settings")
    def api_get_settings():
        return storage.load_settings()

    @app.post("/api/settings")
    def api_save_settings(payload: SettingsPayload):
        data = payload.model_dump()
        if not data["storage_dir"]:
            data.pop("storage_dir")
        return storage.save_settings(data)

    @app.post("/api/settings/test-gemini")
    def api_test_gemini(payload: GeminiTestPayload):
        ok, message = verify_gemini_api_key(payload.api_key)
        return {"ok": ok, "message": message}

    @app.get("/api/accounts")
    def api_accounts():
        settings = storage.load_settings()
        sess_root = Path(settings["sessions_dir"])
        out = []
        for key, meta in PLATFORMS.items():
            out.append(
                {
                    "id": key,
                    "name": meta["name"],
                    "connected": is_platform_connected(sess_root, key),
                }
            )
        return {"accounts": out}

    @app.post("/api/accounts/connect/{platform_key}")
    def api_connect_account(platform_key: str):
        if platform_key not in PLATFORMS:
            raise HTTPException(status_code=400, detail="Unsupported platform")
        settings = storage.load_settings()
        threading.Thread(
            target=connect_account,
            args=(settings["sessions_dir"], platform_key, settings.get("browser_channel", "auto"), 180),
            daemon=True,
        ).start()
        return {"started": True, "platform": platform_key, "message": "Browser launched for login. Close browser when finished."}

    @app.post("/api/jobs")
    def api_start_job(payload: JobStartPayload):
        job_id = job_mgr.start_pipeline_job(
            source_url=payload.source_url.strip(),
            template_id=payload.template_id,
            clip_count=max(1, min(10, payload.clip_count)),
            streamer=payload.streamer.strip() or "Creator",
            game=payload.game.strip() or "Highlights",
            preset_name=payload.preset_name.strip(),
            auto_upload_first=payload.auto_upload_first,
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
        for c in clips:
            c["video_url"] = f"/api/clips/{c['id']}/video"
            c["thumbnail_url"] = f"/api/clips/{c['id']}/thumb"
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

    @app.post("/api/clips/{clip_id}/publish")
    def api_publish_clip(clip_id: str, payload: PublishPayload):
        clip = storage.get_clip(clip_id)
        if not clip:
            raise HTTPException(status_code=404, detail="Clip not found")
        res = publish_clip_to_platforms(storage, clip_id, payload.platforms)
        updated = storage.get_clip(clip_id)
        return {"results": res, "clip": updated}

    return app
