"""Background autonomous job runner: Analyze -> Clip -> Transcribe -> Render -> Auto-Upload."""

from datetime import datetime, timezone
from pathlib import Path
import threading
import time
import uuid

from clipforge.ai.gemini_analyzer import analyze_transcript_for_clips
from clipforge.ai.key_pool import build_ordered_key_pool
from clipforge.discovery.roman_urdu import has_non_latin_indic_urdu, romanize_cues_if_needed
from clipforge.discovery.stream_finder import download_segment, download_subtitles, fetch_stream_metadata
from clipforge.discovery.subtitle_peaks import parse_vtt_file
from clipforge.discovery.transcriber import (
    chunk_cues_for_reels,
    slice_cues_for_window,
    transcribe_video_local,
    write_srt_file,
)
from clipforge.editor.facecam_locator import load_preset
from clipforge.editor.renderer import extract_thumbnail, probe_video_info, render_vertical_clip
from clipforge.editor.smart_editor import trim_dead_air_and_remap_cues
from clipforge.editor.templates import get_template
from clipforge.publisher.facebook_reels import publish_facebook_post
from clipforge.publisher.instagram_reels import publish_instagram_reel
from clipforge.publisher.seo_pack import write_post_pack_markdown
from clipforge.publisher.session_manager import get_session_dir, is_platform_connected
from clipforge.publisher.tiktok import publish_tiktok
from clipforge.publisher.youtube_shorts import publish_youtube_short
from clipforge.studio.scheduler_worker import assign_next_daily_slot
from clipforge.studio.storage import StudioStorage


def _seconds_to_hms(sec: float) -> str:
    val = max(0.0, float(sec))
    total = int(val)
    frac = val - total
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if frac >= 0.05:
        return f"{h:02d}:{m:02d}:{s + frac:05.2f}"
    return f"{h:02d}:{m:02d}:{s:02d}"


def publish_clip_to_platforms(
    storage: StudioStorage,
    clip_id: str,
    platforms: list[str],
    headless: bool | None = None,
) -> dict:
    """Publish a rendered clip silently in the background across connected platforms and persist status."""
    clip = storage.get_clip(clip_id)
    if not clip:
        raise KeyError(f"Clip not found: {clip_id}")
    settings = storage.load_settings()
    sessions_dir = Path(settings["sessions_dir"])
    browser_ch = settings.get("browser_channel", "auto")
    run_headless = bool(settings.get("silent_background_uploads", True)) if headless is None else bool(headless)
    video_path = Path(clip["video_path"])

    results = {}
    for plat in platforms:
        if not is_platform_connected(sessions_dir, plat):
            storage.record_upload_result(clip_id, plat, False, f"Account not connected ({plat})")
            results[plat] = "not_connected"
            continue
        sess = get_session_dir(sessions_dir, plat)
        try:
            ok = False
            shot = video_path.with_name(f"{video_path.stem}_{plat}_proof.png")
            if plat == "youtube":
                ok = publish_youtube_short(
                    video_path,
                    clip["youtube_title"],
                    clip["youtube_description"],
                    sess,
                    screenshot_path=shot,
                    headless=run_headless,
                    browser_channel=browser_ch,
                )
            elif plat == "tiktok":
                ok = publish_tiktok(
                    video_path,
                    clip["tiktok_caption"],
                    sess,
                    screenshot_path=shot,
                    headless=run_headless,
                    browser_channel=browser_ch,
                )
            elif plat == "instagram":
                ok = publish_instagram_reel(
                    video_path,
                    clip["instagram_caption"],
                    sess,
                    screenshot_path=shot,
                    headless=run_headless,
                    browser_channel=browser_ch,
                )
            elif plat == "facebook":
                ok = publish_facebook_post(
                    video_path,
                    clip["instagram_caption"],
                    sess,
                    screenshot_path=shot,
                    headless=run_headless,
                    browser_channel=browser_ch,
                    remote_selectors_url=settings.get("remote_selectors_url", ""),
                )
            storage.record_upload_result(clip_id, plat, bool(ok), "Upload verified" if ok else "Upload incomplete")
            results[plat] = "uploaded" if ok else "failed"
        except Exception as exc:
            storage.record_upload_result(clip_id, plat, False, str(exc)[:260])
            results[plat] = f"error: {exc}"
    return results


class JobManager:
    """Thread-safe async job tracker for ClipForge Studio pipeline executions."""

    def __init__(self, storage: StudioStorage):
        self.storage = storage
        self.jobs: dict[str, dict] = {}
        self.scans: dict[str, dict] = {}
        self._lock = threading.Lock()

    def _resolve_active_ai(self, settings: dict) -> tuple[str, str, str, list[dict]]:
        pool = build_ordered_key_pool(settings)
        if pool:
            first = pool[0]
            return first["provider"], first["api_key"], first["model"], pool
        ai_provider = settings.get("ai_provider", "gemini")
        return ai_provider, "", settings.get("ai_model", ""), []

    def analyze_source_candidates(
        self,
        source_url: str,
        clip_count: int = 6,
        streamer: str = "Creator",
        game: str = "Highlights",
        category: str = "gaming",
    ) -> dict:
        """Scan video once and return top AI-scored viral candidate clips so user can pick before rendering."""
        settings = self.storage.load_settings()
        scan_id = f"scan_{uuid.uuid4().hex[:8]}"
        tmp_dir = self.storage.data_root / "scan_cache" / scan_id
        tmp_dir.mkdir(parents=True, exist_ok=True)

        is_local = Path(source_url).exists()
        cues: list[dict] = []
        chapters: list[dict] = []
        heatmap: list[dict] = []
        video_title = Path(source_url).stem if is_local else "Livestream Highlight"
        duration = 120.0

        if is_local:
            info = probe_video_info(source_url)
            duration = max(12.0, info["duration"])
            cues = transcribe_video_local(source_url, model_size="tiny", download_root=self.storage.data_root / "models")
        else:
            sess_dir = settings.get("sessions_dir")
            meta = fetch_stream_metadata(source_url, max_comments=60, sessions_dir=sess_dir)
            video_title = meta.get("title") or video_title
            duration = float(meta.get("duration") or 600.0)
            chapters = meta.get("chapters") or []
            heatmap = meta.get("heatmap") or []
            if streamer == "Creator" and meta.get("channel"):
                streamer = str(meta["channel"])
            vtts = download_subtitles(source_url, tmp_dir, sessions_dir=sess_dir)
            if vtts:
                cues = parse_vtt_file(vtts[0])

        ai_provider, active_key, ai_model, key_pool = self._resolve_active_ai(settings)
        analysis = analyze_transcript_for_clips(
            cues=cues,
            video_title=video_title,
            streamer=streamer,
            game=game,
            clip_count=max(1, min(6, clip_count)),
            total_duration=duration,
            api_key=active_key,
            provider=ai_provider,
            model=ai_model,
            chapters=chapters,
            heatmap=heatmap,
            category=category,
            key_pool=key_pool,
        )
        with self._lock:
            self.scans[scan_id] = {
                "source_url": source_url,
                "video_title": video_title,
                "duration": duration,
                "streamer": streamer,
                "game": game,
                "category": category,
                "engine": analysis.get("engine", "local"),
                "cues": cues,
            }
        return {
            "scan_id": scan_id,
            "video_title": video_title,
            "duration": duration,
            "streamer": streamer,
            "game": game,
            "engine": analysis["engine"],
            "candidates": analysis["clips"],
        }

    def _update(self, job_id: str, **fields) -> None:
        with self._lock:
            job = self.jobs[job_id]
            job.update(fields)
            if "log" in fields:
                pass

    def _log(self, job_id: str, msg: str) -> None:
        with self._lock:
            ts = time.strftime("%H:%M:%S")
            self.jobs[job_id]["logs"].append(f"[{ts}] {msg}")

    def get_job(self, job_id: str) -> dict | None:
        with self._lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None

    def list_jobs(self) -> list[dict]:
        with self._lock:
            return [dict(j) for j in reversed(list(self.jobs.values()))]

    def start_pipeline_job(
        self,
        source_url: str,
        template_id: str,
        clip_count: int = 3,
        streamer: str = "Creator",
        game: str = "Highlights",
        preset_name: str = "",
        auto_upload_first: bool = True,
        selected_plans: list[dict] | None = None,
        scan_id: str = "",
        trim_silence: bool = False,
        category: str = "gaming",
        auto_schedule_rest: bool = False,
    ) -> str:
        job_id = f"job_{uuid.uuid4().hex[:8]}"
        with self._lock:
            self.jobs[job_id] = {
                "id": job_id,
                "source_url": source_url,
                "template_id": template_id,
                "clip_count": len(selected_plans) if selected_plans else clip_count,
                "status": "running",
                "stage": "Initializing",
                "progress": 5,
                "logs": [],
                "created_clips": [],
                "ai_engine_used": "",
                "error": "",
            }

        t = threading.Thread(
            target=self._run_worker,
            args=(
                job_id,
                source_url,
                template_id,
                clip_count,
                streamer,
                game,
                preset_name,
                auto_upload_first,
                selected_plans,
                scan_id,
                trim_silence,
                category,
                auto_schedule_rest,
            ),
            daemon=True,
        )
        t.start()
        return job_id

    def _run_worker(
        self,
        job_id: str,
        source_url: str,
        template_id: str,
        clip_count: int,
        streamer: str,
        game: str,
        preset_name: str,
        auto_upload_first: bool,
        selected_plans: list[dict] | None = None,
        scan_id: str = "",
        trim_silence: bool = False,
        category: str = "gaming",
        auto_schedule_rest: bool = False,
    ) -> None:
        try:
            settings = self.storage.load_settings()
            clips_root = Path(settings["storage_dir"]) / job_id
            raw_dir = clips_root / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            ai_provider, active_key, ai_model, key_pool = self._resolve_active_ai(settings)
            engine_used = "local-fallback"

            is_local = Path(source_url).exists()
            cues: list[dict] = []
            chapters: list[dict] = []
            heatmap: list[dict] = []
            video_title = Path(source_url).stem if is_local else "Livestream Highlight"
            duration = 120.0

            cached_scan = self.scans.get(scan_id) if scan_id else None
            if selected_plans and cached_scan:
                cues = cached_scan.get("cues", [])
                video_title = cached_scan.get("video_title", video_title)
                duration = cached_scan.get("duration", duration)
                engine_used = cached_scan.get("engine", engine_used)
                self._log(job_id, f"Using user-approved selection: {len(selected_plans)} viral clips from '{video_title}' [{engine_used}].")
                plans_to_render = selected_plans
            else:
                self._update(job_id, stage="Analyzing Source & Extracting Transcript", progress=15)
                self._log(job_id, f"Inspecting source: {source_url}")
                if is_local:
                    info = probe_video_info(source_url)
                    duration = max(12.0, info["duration"])
                    models_dir = self.storage.data_root / "models"
                    first_time_note = "" if (models_dir.exists() and any(models_dir.iterdir())) else " (first-time offline Whisper download ~75 MB)"
                    self._log(job_id, f"Local video probed ({info['width']}x{info['height']}, {duration:.1f}s). Transcribing locally{first_time_note}...")
                    cues = transcribe_video_local(source_url, model_size="tiny", download_root=models_dir)
                else:
                    sess_dir = settings.get("sessions_dir")
                    meta = fetch_stream_metadata(source_url, max_comments=60, sessions_dir=sess_dir)
                    video_title = meta.get("title") or video_title
                    duration = float(meta.get("duration") or 600.0)
                    chapters = meta.get("chapters") or []
                    heatmap = meta.get("heatmap") or []
                    if streamer == "Creator" and meta.get("channel"):
                        streamer = str(meta["channel"])
                    self._log(job_id, f"VOD loaded: {video_title} ({duration/60:.1f} mins). Fetching subtitles...")
                    vtts = download_subtitles(source_url, raw_dir, sessions_dir=sess_dir)
                    if vtts:
                        cues = parse_vtt_file(vtts[0])
                        self._log(job_id, f"Parsed {len(cues)} raw transcript cues from {vtts[0].name}.")
                    else:
                        self._log(job_id, "No VTT captions found on VOD; will transcribe downloaded clips offline.")

                if selected_plans:
                    plans_to_render = selected_plans
                    self._log(job_id, f"Rendering {len(plans_to_render)} user-selected viral clips.")
                else:
                    self._update(job_id, stage="AI Selecting Viral Moments & Writing Rich SEO", progress=35)
                    analysis = analyze_transcript_for_clips(
                        cues=cues,
                        video_title=video_title,
                        streamer=streamer,
                        game=game,
                        clip_count=clip_count,
                        total_duration=duration,
                        api_key=active_key,
                        provider=ai_provider,
                        model=ai_model,
                        chapters=chapters,
                        heatmap=heatmap,
                        category=category,
                        key_pool=key_pool,
                        progress_cb=lambda msg: self._log(job_id, msg),
                    )
                    plans_to_render = analysis["clips"]
                    engine_used = analysis.get("engine", engine_used)
                    self._update(job_id, ai_engine_used=engine_used)
                    self._log(job_id, f"Clip selection & rich SEO complete via [{engine_used}]: {len(plans_to_render)} clips planned.")

            tmpl = get_template(template_id)
            preset_obj = load_preset(preset_name) if preset_name else None
            exact_voice_sync = bool(settings.get("exact_voice_sync", True))
            first_upload_thread: threading.Thread | None = None

            created_ids = []
            total_clips = max(1, len(plans_to_render))

            for idx, plan in enumerate(plans_to_render, start=1):
                pct = 40 + int((idx - 1) / total_clips * 45)
                self._update(job_id, stage=f"Downloading & Editing Clip {idx}/{total_clips}", progress=pct)
                raw_seg = raw_dir / f"raw_clip_{idx:02d}.mp4"
                out_mp4 = clips_root / f"clip_{idx:02d}_{template_id}.mp4"
                out_jpg = clips_root / f"clip_{idx:02d}_{template_id}.jpg"
                out_srt = clips_root / f"clip_{idx:02d}_{template_id}.srt"
                out_pack = clips_root / f"clip_{idx:02d}_{template_id}.POST_PACK.md"

                start_hms = _seconds_to_hms(plan["start_sec"])
                end_hms = _seconds_to_hms(plan["end_sec"])
                self._log(job_id, f"Clip #{idx}: {start_hms} -> {end_hms} | Hook: {plan['hook']}")
                try:
                    download_segment(
                        source_url,
                        start_hms,
                        end_hms,
                        raw_seg,
                        sessions_dir=settings.get("sessions_dir"),
                        progress_cb=lambda msg, i=idx: self._log(job_id, f"Clip #{i}: {msg}"),
                        source_duration_sec=duration,
                    )
                except Exception as dl_exc:
                    if created_ids:
                        self._log(job_id, f"⚠ Clip #{idx} download skipped ({dl_exc}). Continuing with remaining clips...")
                        continue
                    raise

                # EXACT VOICE-SYNCED TRANSCRIPTION (millisecond word_timestamps on the actual cut clip!)
                clip_dur = max(10.0, float(plan["end_sec"]) - float(plan["start_sec"]))
                seg_cues: list[dict] = []
                if exact_voice_sync:
                    try:
                        models_dir = self.storage.data_root / "models"
                        first_dl = "" if (models_dir.exists() and any(models_dir.iterdir())) else " (first-time ~75 MB Whisper download)"
                        self._log(job_id, f"Clip #{idx}: Running exact word-level voice-sync transcription{first_dl}...")
                        whisper_cues = transcribe_video_local(
                            raw_seg,
                            model_size="tiny",
                            download_root=models_dir,
                            word_timestamps=True,
                        )
                        if whisper_cues:
                            seg_cues = whisper_cues
                    except Exception:
                        seg_cues = []

                if not seg_cues and cues:
                    seg_cues = slice_cues_for_window(cues, plan["start_sec"], plan["end_sec"])

                last_covered = max((float(c.get("rel_end", 0)) for c in seg_cues), default=0.0)
                if not seg_cues or (clip_dur - last_covered) > 8.0:
                    try:
                        whisper_cues = transcribe_video_local(
                            raw_seg,
                            model_size="tiny",
                            download_root=self.storage.data_root / "models",
                            word_timestamps=True,
                        )
                        if whisper_cues:
                            seg_cues = whisper_cues
                    except Exception:
                        pass

                if settings.get("roman_urdu_captions", True) and any(
                    has_non_latin_indic_urdu(str(c.get("text", ""))) for c in seg_cues
                ):
                    self._log(job_id, f"Clip #{idx}: Converting ALL {len(seg_cues)} Hindi/Urdu speech lines into Roman Urdu...")
                    seg_cues = romanize_cues_if_needed(
                        seg_cues,
                        api_key=active_key,
                        provider=ai_provider,
                        model=ai_model,
                    )

                render_input = raw_seg
                if trim_silence:
                    trimmed_seg = raw_dir / f"trimmed_clip_{idx:02d}.mp4"
                    render_input, seg_cues, saved_sec = trim_dead_air_and_remap_cues(
                        raw_seg, trimmed_seg, seg_cues, duration=clip_dur
                    )
                    if saved_sec > 0:
                        self._log(job_id, f"Clip #{idx}: Auto Jump-Cut trimmed {saved_sec:.1f}s of dead pauses & re-synced captions.")

                pop_subtitles = chunk_cues_for_reels(seg_cues, max_words=3, color=tmpl.subtitle_color, max_cues=None, max_chars=18)
                self._log(job_id, f"Clip #{idx}: Generated {len(pop_subtitles)} voice-synced single-line pop captions.")
                write_srt_file(pop_subtitles, out_srt)

                render_vertical_clip(
                    input_video=render_input,
                    output_video=out_mp4,
                    header_top=plan["header_top"],
                    header_main=plan["header_main"],
                    template_id=template_id,
                    preset=preset_obj,
                    subtitles=pop_subtitles,
                )
                extract_thumbnail(out_mp4, out_jpg, at_sec=2.0)
                write_post_pack_markdown(plan, out_mp4, out_pack)

                clip_id = f"{job_id}_c{idx:02d}"
                transcript_preview = " ".join(c.text for c in pop_subtitles[:8])
                record = {
                    "id": clip_id,
                    "job_id": job_id,
                    "clip_index": idx,
                    "title": plan["youtube_title"],
                    "hook": plan["hook"],
                    "template_id": template_id,
                    "template_name": tmpl.name,
                    "category": category,
                    "ai_engine_used": engine_used,
                    "duration_sec": round(plan["end_sec"] - plan["start_sec"], 1),
                    "video_path": str(out_mp4),
                    "thumbnail_path": str(out_jpg),
                    "srt_path": str(out_srt),
                    "post_pack_path": str(out_pack),
                    "transcript_preview": transcript_preview,
                    "youtube_title": plan["youtube_title"],
                    "youtube_description": plan["youtube_description"],
                    "tiktok_caption": plan["tiktok_caption"],
                    "instagram_caption": plan["instagram_caption"],
                    "uploaded": False,
                    "upload_banner": "Ready on local disk",
                    "uploads": {},
                    "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                }
                self.storage.upsert_clip(record)
                created_ids.append(clip_id)

                # INSTANT CLIP #1 SILENT BACKGROUND AUTO-UPLOAD (fires immediately without waiting for clips #2..#6!)
                if idx == 1 and auto_upload_first:
                    target_plats = settings.get("auto_upload_platforms") or ["youtube", "tiktok", "instagram", "facebook"]
                    connected = [p for p in target_plats if is_platform_connected(settings["sessions_dir"], p)]
                    if connected:
                        self._log(job_id, f"🚀 Clip #1 ready — auto-uploading silently in background to {', '.join(connected)}...")

                        def _bg_upload_first(cid=clip_id, plats=connected):
                            pub_res = publish_clip_to_platforms(self.storage, cid, plats)
                            self._log(job_id, f"Clip #1 background upload finished: {pub_res}")

                        first_upload_thread = threading.Thread(target=_bg_upload_first, daemon=True)
                        first_upload_thread.start()
                    else:
                        self._log(job_id, "Auto-publish skipped: connect YouTube/TikTok/Instagram/Facebook accounts in Tab 4 first.")
                elif idx > 1 and auto_schedule_rest:
                    # Auto-schedule remaining clips into daily slots for hands-free sleep-mode posting!
                    target_plats = settings.get("auto_upload_platforms") or ["youtube", "tiktok", "instagram", "facebook"]
                    connected = [p for p in target_plats if is_platform_connected(settings["sessions_dir"], p)]
                    if connected:
                        existing_posts = self.storage.list_scheduled_posts()
                        slot = assign_next_daily_slot(settings.get("daily_slots", ["17:00", "19:00"]), existing_posts)
                        self.storage.upsert_scheduled_post(
                            {
                                "id": f"sched_{uuid.uuid4().hex[:8]}",
                                "clip_id": clip_id,
                                "media_path": str(out_mp4.resolve()),
                                "media_name": out_mp4.name,
                                "media_type": "video",
                                "caption": plan["tiktok_caption"],
                                "youtube_title": plan["youtube_title"],
                                "youtube_description": plan["youtube_description"],
                                "platforms": connected,
                                "schedule_mode": "daily_slot",
                                "scheduled_at": slot,
                                "status": "pending",
                                "results": {},
                                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                            }
                        )
                        self._log(job_id, f"⏰ Clip #{idx} auto-scheduled for {slot} on {', '.join(connected)}.")

            self._update(job_id, created_clips=created_ids, progress=92)
            if first_upload_thread and first_upload_thread.is_alive():
                self._update(job_id, stage="Finishing Silent Background Upload of Clip #1", progress=96)
                first_upload_thread.join(timeout=180)

            self._update(job_id, status="completed", stage="Completed", progress=100)
            self._log(job_id, f"All {len(created_ids)} clips saved locally & ready on Dashboard (Engine: {engine_used})!")
        except Exception as exc:
            self._log(job_id, f"Pipeline error: {exc}")
            self._update(job_id, status="failed", stage="Failed", error=str(exc))
