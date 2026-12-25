"""Background autonomous job runner: Analyze -> Clip -> Transcribe -> Render -> Auto-Upload."""

from datetime import datetime, timezone
from pathlib import Path
import threading
import time
import uuid

from clipforge.ai.gemini_analyzer import analyze_transcript_for_clips
from clipforge.ai.key_pool import build_ordered_key_pool
from clipforge.discovery.parts_splitter import build_sequential_part_plans
from clipforge.discovery.roman_urdu import ensure_roman_urdu_plan, has_non_latin_indic_urdu, romanize_cues_if_needed
from clipforge.discovery.stream_finder import download_full_source, download_segment, download_subtitles, fetch_stream_metadata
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
from clipforge.publisher.meta_graph import publish_facebook_page_video_api
from clipforge.publisher.seo_pack import generate_seo_pack, write_post_pack_markdown
from clipforge.publisher.session_manager import get_session_dir, is_platform_connected, platform_browser_lock
from clipforge.publisher.tiktok import publish_tiktok
from clipforge.publisher.youtube_shorts import publish_youtube_short
from clipforge.studio.scheduler_worker import assign_next_daily_slot, slots_for_posts_per_day
from clipforge.studio.storage import StudioStorage
from clipforge.studio.webhooks import emit_webhook_event


def _seconds_to_hms(sec: float) -> str:
    val = max(0.0, float(sec))
    total = int(val)
    frac = val - total
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if frac >= 0.05:
        return f"{h:02d}:{m:02d}:{s + frac:05.2f}"
    return f"{h:02d}:{m:02d}:{s:02d}"


def _sync_library_upload_to_queue(storage: StudioStorage, clip_id: str, plat: str, ok: bool, detail: str) -> None:
    """Keep matching schedule_queue.json items 100% synced whenever a clip is published from Library."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    for post in storage.list_scheduled_posts():
        if post.get("clip_id") != clip_id:
            continue
        plats = post.get("platforms") or []
        if plat not in plats:
            continue
        res = dict(post.get("results") or {})
        res[plat] = {"status": "posted" if ok else "failed", "detail": detail, "timestamp": ts}
        post["results"] = res
        posted_cnt = sum(1 for p in plats if res.get(p, {}).get("status") == "posted")
        failed_msgs = [f"{p}: {res[p].get('detail', 'failed')}" for p in plats if res.get(p, {}).get("status") == "failed"]
        if posted_cnt == len(plats):
            post["status"] = "posted"
            post["last_error"] = ""
        elif posted_cnt > 0:
            post["status"] = "partial"
            post["last_error"] = " | ".join(failed_msgs)
        elif failed_msgs:
            post["status"] = "failed"
            post["last_error"] = " | ".join(failed_msgs)
        post["last_run_at"] = ts
        storage.upsert_scheduled_post(post)


def publish_clip_to_platforms(
    storage: StudioStorage,
    clip_id: str,
    platforms: list[str],
    headless: bool | None = None,
) -> dict:
    """Publish a rendered clip silently in the background across connected platforms and sync Queue+Library."""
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
        use_meta_fb_api = (
            plat == "facebook"
            and bool(str(settings.get("meta_page_id", "")).strip())
            and bool(str(settings.get("meta_access_token", "")).strip())
        )
        if not use_meta_fb_api and not is_platform_connected(sessions_dir, plat):
            err_msg = f"Account not connected ({plat})"
            storage.record_upload_result(clip_id, plat, False, err_msg)
            _sync_library_upload_to_queue(storage, clip_id, plat, False, err_msg)
            results[plat] = "not_connected"
            continue
        sess = get_session_dir(sessions_dir, plat)
        try:
            ok = False
            shot = video_path.with_name(f"{video_path.stem}_{plat}_proof.png")
            if plat == "facebook" and use_meta_fb_api:
                publish_facebook_page_video_api(
                    video_path,
                    clip["instagram_caption"],
                    page_id=settings["meta_page_id"],
                    access_token=settings["meta_access_token"],
                )
                ok = True
            else:
                with platform_browser_lock(plat, timeout=120.0):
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
            detail_msg = "Upload verified" if ok else "Upload incomplete"
            storage.record_upload_result(clip_id, plat, bool(ok), detail_msg)
            _sync_library_upload_to_queue(storage, clip_id, plat, bool(ok), detail_msg)
            results[plat] = "uploaded" if ok else "failed"
            if ok and settings.get("webhook_url"):
                emit_webhook_event(settings["webhook_url"], "clip_uploaded", {"clip_id": clip_id, "platform": plat, "title": clip.get("title", "")})
        except Exception as exc:
            err_txt = str(exc)[:260]
            storage.record_upload_result(clip_id, plat, False, err_txt)
            _sync_library_upload_to_queue(storage, clip_id, plat, False, err_txt)
            results[plat] = f"error: {exc}"
    return results


class JobManager:
    """Thread-safe async job tracker for ClipForge Studio pipeline executions."""

    def __init__(self, storage: StudioStorage):
        self.storage = storage
        self.jobs: dict[str, dict] = {}
        self.scans: dict[str, dict] = {}
        self._cancel_flags: dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def cancel_job(self, job_id: str) -> bool:
        """Signal a running job to stop cleanly at its next checkpoint."""
        with self._lock:
            ev = self._cancel_flags.get(job_id)
            job = self.jobs.get(job_id)
            if not job or job.get("status") != "running":
                return False
            if ev is not None:
                ev.set()
            job["stage"] = "Cancelling…"
            job["live_status"] = "Cancel requested — stopping safely…"
            return True

    def is_cancelled(self, job_id: str) -> bool:
        with self._lock:
            ev = self._cancel_flags.get(job_id)
            return bool(ev and ev.is_set())

    def _persist_job(self, job_id: str) -> None:
        with self._lock:
            snap = dict(self.jobs.get(job_id) or {})
        if snap:
            snap["finished_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            self.storage.append_job_history(snap)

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
        mode: str = "clips",
        part_count: int = 0,
        part_duration_sec: float = 0.0,
        caption_language_mode: str = "auto",
        bg_music_path: str = "",
        bg_music_volume: float = 0.12,
        mute_original_audio: bool = False,
        posts_per_day: int = 0,
        save_as_draft: bool = False,
    ) -> str:
        job_id = f"job_{uuid.uuid4().hex[:8]}"
        req_count = 1 if mode == "full_caption" else (part_count if mode == "parts" and part_count >= 2 else (len(selected_plans) if selected_plans else clip_count))
        with self._lock:
            self._cancel_flags[job_id] = threading.Event()
            self.jobs[job_id] = {
                "id": job_id,
                "mode": mode,
                "source_url": source_url,
                "template_id": template_id,
                "clip_count": req_count,
                "status": "running",
                "stage": "Initializing",
                "progress": 5,
                "live_status": "Initializing pipeline…",
                "fallback_reason": "",
                "logs": [],
                "created_clips": [],
                "scheduled_count": 0,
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
                mode,
                part_count,
                part_duration_sec,
                caption_language_mode,
                bg_music_path,
                bg_music_volume,
                mute_original_audio,
                posts_per_day,
                save_as_draft,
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
        mode: str = "clips",
        part_count: int = 0,
        part_duration_sec: float = 0.0,
        caption_language_mode: str = "auto",
        bg_music_path: str = "",
        bg_music_volume: float = 0.12,
        mute_original_audio: bool = False,
        posts_per_day: int = 0,
        save_as_draft: bool = False,
    ) -> None:
        try:
            settings = self.storage.load_settings()
            clips_root = Path(settings["storage_dir"]) / job_id
            raw_dir = clips_root / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            ai_provider, active_key, ai_model, key_pool = self._resolve_active_ai(settings)
            engine_used = "local-fallback"
            lang_mode = (caption_language_mode or settings.get("caption_language_mode") or "auto").strip().lower()
            drip_slots = slots_for_posts_per_day(
                posts_per_day or int(settings.get("posts_per_day", 2)),
                settings.get("daily_slots", ["17:00", "19:00"]),
            )
            mode_clean = (mode or "clips").strip().lower()
            target_total = 1 if mode_clean == "full_caption" else max(1, clip_count)

            is_local = Path(source_url).exists()
            cues: list[dict] = []
            chapters: list[dict] = []
            heatmap: list[dict] = []
            video_title = Path(source_url).stem if is_local else "Livestream Highlight"
            video_lang = ""
            duration = 120.0

            cached_scan = self.scans.get(scan_id) if scan_id else None
            if selected_plans and cached_scan and mode_clean == "clips":
                cues = cached_scan.get("cues", [])
                video_title = cached_scan.get("video_title", video_title)
                video_lang = cached_scan.get("video_lang", "")
                duration = cached_scan.get("duration", duration)
                engine_used = cached_scan.get("engine", engine_used)
                self._log(job_id, f"Using user-approved selection: {len(selected_plans)} viral clips from '{video_title}' [{engine_used}].")
                plans_to_render = selected_plans
            else:
                self._update(job_id, stage="Analyzing Source & Extracting Transcript", progress=15)
                self._log(job_id, f"Mode: {mode_clean.upper()} | Source: {source_url} | Captions: {lang_mode.upper()}")
                if is_local:
                    info = probe_video_info(source_url)
                    duration = max(10.0, info["duration"])
                    models_dir = self.storage.data_root / "models"
                    first_time_note = "" if (models_dir.exists() and any(models_dir.iterdir())) else " (first-time offline Whisper download ~75 MB)"
                    self._log(job_id, f"Local video probed ({info['width']}x{info['height']}, {duration:.1f}s). Transcribing locally{first_time_note}...")
                    try:
                        cues = transcribe_video_local(source_url, model_size="auto", download_root=models_dir, language_mode=lang_mode)
                        self._log(job_id, f"Transcribed {len(cues)} synced cues.")
                    except Exception as w_exc:
                        self._log(job_id, f"⚠ Whisper warning: {w_exc}")
                        cues = []
                else:
                    sess_dir = settings.get("sessions_dir")
                    meta = fetch_stream_metadata(source_url, max_comments=60, sessions_dir=sess_dir)
                    video_title = meta.get("title") or video_title
                    video_lang = str(meta.get("language") or "").lower()
                    duration = float(meta.get("duration") or 600.0)
                    chapters = meta.get("chapters") or []
                    heatmap = meta.get("heatmap") or []
                    if streamer == "Creator" and meta.get("channel"):
                        streamer = str(meta["channel"])
                    lang_badge = f" · Lang: {video_lang.upper()}" if video_lang else ""
                    self._log(job_id, f"VOD loaded: {video_title} ({duration/60:.1f} mins{lang_badge}). Fetching subtitles...")
                    vtts = download_subtitles(
                        source_url,
                        raw_dir,
                        sessions_dir=sess_dir,
                        preferred_lang=video_lang,
                        language_mode=lang_mode,
                        manual_sub_langs=meta.get("manual_sub_langs") or [],
                    )
                    if vtts:
                        cues = parse_vtt_file(vtts[0])
                        self._log(job_id, f"Parsed {len(cues)} native transcript cues from {vtts[0].name}.")
                    else:
                        self._log(job_id, "No VTT captions found on VOD; will transcribe downloaded clips offline with Whisper.")

                if mode_clean == "full_caption":
                    pack = generate_seo_pack(streamer=streamer, game=game or video_title, hook=video_title, category=category)
                    plans_to_render = [
                        {
                            "clip_index": 1,
                            "start_sec": 0.0,
                            "end_sec": duration,
                            "start_hms": _seconds_to_hms(0.0),
                            "end_hms": _seconds_to_hms(duration),
                            "duration_sec": round(duration, 1),
                            "viral_score": 95,
                            "hook": video_title[:70],
                            "header_top": f"{streamer.upper()} · FULL VIDEO",
                            "header_main": video_title[:32].upper(),
                            "reason": "Full long-video captioning & editable draft mode (zero clipping).",
                            "youtube_title": f"{video_title[:85]} #Shorts" if duration <= 65 else video_title[:96],
                            **{k: v for k, v in pack.items() if k != "youtube_title"},
                        }
                    ]
                    engine_used = "full-caption-studio"
                    save_as_draft = True
                    auto_upload_first = False
                    self._log(job_id, "Full Video Captioner ready — full video will be saved as an editable Draft.")
                elif mode_clean == "parts":
                    plans_to_render = build_sequential_part_plans(
                        total_duration=duration,
                        video_title=video_title,
                        streamer=streamer,
                        game=game,
                        category=category,
                        part_count=part_count,
                        part_duration_sec=part_duration_sec,
                        cues=cues,
                    )
                    target_total = len(plans_to_render)
                    engine_used = f"sequential-parts ({target_total})"
                    self._log(job_id, f"Sequential Parts Splitter created {target_total} ordered parts (no AI clipping).")
                elif selected_plans:
                    plans_to_render = selected_plans
                    target_total = len(selected_plans)
                    self._log(job_id, f"Rendering {len(plans_to_render)} user-selected viral clips.")
                else:
                    # SMART BACKFILL POOL: request +3 backup candidates so download failures NEVER shrink user's requested count!
                    pool_request = min(10, clip_count + 3)
                    self._update(job_id, stage="AI Selecting Viral Moments & Writing Rich SEO", progress=35)
                    analysis = analyze_transcript_for_clips(
                        cues=cues,
                        video_title=video_title,
                        streamer=streamer,
                        game=game,
                        clip_count=pool_request,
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
                    fb_reason = str(analysis.get("fallback_reason") or "")
                    self._update(job_id, ai_engine_used=engine_used, fallback_reason=fb_reason)
                    if fb_reason:
                        self._log(job_id, f"AI fallback active ({fb_reason}) — using smart local highlight picker.")
                    self._log(job_id, f"AI planned {len(plans_to_render)} candidates (target: {target_total} clips + {max(0, len(plans_to_render) - target_total)} backups) via [{engine_used}].")

            tmpl = get_template(template_id)
            preset_obj = load_preset(preset_name) if preset_name else None
            exact_voice_sync = bool(settings.get("exact_voice_sync", True))
            first_upload_thread: threading.Thread | None = None

            created_ids: list[str] = []
            scheduled_count = 0
            skipped_failures = 0

            # In Mode 3 (parts) on a remote URL, download compact 720p source ONCE with real-time %
            # instead of making 5 separate slow FFmpeg range-seek requests to YouTube!
            if mode_clean == "parts" and not is_local and plans_to_render:
                cached_parts_src = raw_dir / "_source_cache.mp4"
                self._log(job_id, "Downloading compact 720p source ONCE for fast local part splitting...")
                def _parts_dl_pct(sub_pct: float, msg: str) -> None:
                    overall = 18 + int((sub_pct / 100.0) * 24)
                    self._update(job_id, stage="Downloading Source Video", progress=overall, live_status=msg)
                download_full_source(
                    source_url,
                    cached_parts_src,
                    sessions_dir=settings.get("sessions_dir"),
                    progress_cb=lambda msg: self._log(job_id, msg),
                    progress_pct_cb=_parts_dl_pct,
                )

            for cand_idx, plan in enumerate(plans_to_render, start=1):
                if self.is_cancelled(job_id):
                    self._update(job_id, status="cancelled", stage="Cancelled", live_status="Job stopped by user.")
                    self._log(job_id, "Job cancelled cleanly by user.")
                    self._persist_job(job_id)
                    return
                if len(created_ids) >= target_total:
                    break
                idx = len(created_ids) + 1
                base_start = 42 if (mode_clean == "parts" and not is_local) else 18 if mode_clean == "full_caption" else 38
                span_total = 93 - base_start
                slot_start = base_start + ((idx - 1) / max(1, target_total)) * span_total
                slot_span = span_total / max(1, target_total)

                def _item_pct(stage_label: str, local_frac: float, msg: str, _ss=slot_start, _sp=slot_span) -> None:
                    ov = max(5, min(96, int(round(_ss + max(0.0, min(1.0, local_frac)) * _sp))))
                    self._update(job_id, stage=stage_label, progress=ov, live_status=msg)

                label_noun = "Part" if mode_clean == "parts" else ("Full Video" if mode_clean == "full_caption" else "Clip")
                _item_pct(f"Downloading {label_noun} {idx}/{target_total}", 0.0, f"Preparing {label_noun} {idx}/{target_total}…")
                raw_seg = raw_dir / f"raw_clip_{idx:02d}.mp4"
                out_mp4 = clips_root / f"clip_{idx:02d}_{template_id}.mp4"
                out_jpg = clips_root / f"clip_{idx:02d}_{template_id}.jpg"
                out_srt = clips_root / f"clip_{idx:02d}_{template_id}.srt"
                out_pack = clips_root / f"clip_{idx:02d}_{template_id}.POST_PACK.md"

                start_hms = _seconds_to_hms(plan["start_sec"])
                end_hms = _seconds_to_hms(plan["end_sec"])
                self._log(job_id, f"{label_noun} #{idx}: {start_hms} -> {end_hms} | {plan['hook']}")
                try:
                    if mode_clean == "full_caption" and is_local:
                        raw_seg = Path(source_url)
                        _item_pct(f"Loaded {label_noun} {idx}/{target_total}", 0.35, "Local video ready — preparing captions…")
                    else:
                        download_segment(
                            source_url,
                            start_hms,
                            end_hms,
                            raw_seg,
                            sessions_dir=settings.get("sessions_dir"),
                            progress_cb=lambda msg, i=idx, ln=label_noun: self._log(job_id, f"{ln} #{i}: {msg}"),
                            source_duration_sec=duration,
                            progress_pct_cb=lambda p, m, i=idx, ln=label_noun: _item_pct(
                                f"Downloading {ln} {i}/{target_total}",
                                (p / 100.0) * 0.35,
                                f"{ln} #{i}: {m}",
                            ),
                        )
                except Exception as dl_exc:
                    skipped_failures += 1
                    remaining_backups = len(plans_to_render) - cand_idx
                    if remaining_backups > 0 and (len(created_ids) + remaining_backups) >= target_total:
                        self._log(job_id, f"⚠ Candidate #{cand_idx} download failed ({str(dl_exc)[:120]}) — trying backup candidate...")
                        continue
                    if created_ids:
                        self._log(job_id, f"⚠ {label_noun} #{idx} download skipped ({str(dl_exc)[:120]}).")
                        continue
                    raise

                # EXACT VOICE-SYNCED CAPTIONS:
                # ALWAYS prefer clean native YouTube VTT captions (e.g. human subs.hi.vtt) over 39M-param Whisper-tiny!
                # Only fall back to offline Whisper when VTT is missing/too sparse.
                clip_dur = max(5.0, float(plan["end_sec"]) - float(plan["start_sec"]))
                seg_cues: list[dict] = []
                vtt_slice = slice_cues_for_window(cues, plan["start_sec"], plan["end_sec"]) if cues else []
                use_vtt_directly = len(vtt_slice) >= 3

                if use_vtt_directly:
                    seg_cues = vtt_slice
                    self._log(job_id, f"{label_noun} #{idx}: Using {len(seg_cues)} accurate native VTT captions (sharpest Hinglish/Urdu accuracy).")
                    _item_pct(f"Captions Synced {label_noun} {idx}/{target_total}", 0.55, f"Using {len(seg_cues)} native VTT captions…")
                elif exact_voice_sync or mode_clean == "full_caption":
                    try:
                        models_dir = self.storage.data_root / "models"
                        first_dl = "" if (models_dir.exists() and any(models_dir.iterdir())) else " (first-time ~75 MB Whisper download)"
                        self._log(job_id, f"{label_noun} #{idx}: Transcribing voice-synced captions ({lang_mode}){first_dl}...")
                        whisper_cues = transcribe_video_local(
                            raw_seg,
                            model_size="auto",
                            download_root=models_dir,
                            word_timestamps=True,
                            language_mode=lang_mode,
                            source_language=video_lang,
                            total_duration=clip_dur,
                            progress_cb=lambda p, m, i=idx, ln=label_noun: _item_pct(
                                f"Transcribing {ln} {i}/{target_total}",
                                0.35 + (p / 100.0) * 0.20,
                                f"{ln} #{i}: {m}",
                            ),
                        )
                        if whisper_cues:
                            seg_cues = whisper_cues
                    except Exception as w_exc:
                        self._log(job_id, f"⚠ Whisper transcription warning on {label_noun} #{idx}: {w_exc}")
                        seg_cues = []

                if not seg_cues and vtt_slice:
                    seg_cues = vtt_slice

                # STRICT LANGUAGE -> CAPTION MATRIX:
                # English -> English untouched | Urdu/Hindi/Hinglish -> Roman Urdu (ZERO Devanagari/Urdu script boxes!)
                should_romanize = (lang_mode == "roman_urdu") or (
                    lang_mode == "auto" and bool(settings.get("roman_urdu_captions", True))
                )
                if should_romanize and any(has_non_latin_indic_urdu(str(c.get("text", ""))) for c in seg_cues):
                    self._log(job_id, f"{label_noun} #{idx}: Converting {len(seg_cues)} Urdu/Hindi lines -> Roman Urdu (keeping English intact)...")
                    seg_cues = romanize_cues_if_needed(
                        seg_cues,
                        api_key=active_key,
                        provider=ai_provider,
                        model=ai_model,
                        progress_cb=lambda p, m, i=idx, ln=label_noun: _item_pct(
                            f"Roman Urdu {ln} {i}/{target_total}",
                            0.55 + (p / 100.0) * 0.10,
                            f"{ln} #{i}: {m}",
                        ),
                    )

                render_input = raw_seg
                if trim_silence and mode_clean != "full_caption":
                    trimmed_seg = raw_dir / f"trimmed_clip_{idx:02d}.mp4"
                    render_input, seg_cues, saved_sec = trim_dead_air_and_remap_cues(
                        raw_seg, trimmed_seg, seg_cues, duration=clip_dur
                    )
                    if saved_sec > 0:
                        self._log(job_id, f"{label_noun} #{idx}: Auto Jump-Cut trimmed {saved_sec:.1f}s of dead pauses.")

                # Guarantee ZERO Hindi/Urdu/Tamil script in headers (prevents □□□ boxes!), titles, descriptions & hashtags!
                should_romanize = (lang_mode == "roman_urdu") or (
                    lang_mode == "auto" and bool(settings.get("roman_urdu_captions", True))
                )
                if should_romanize:
                    plan = ensure_roman_urdu_plan(
                        plan,
                        api_key=active_key,
                        provider=ai_provider,
                        model=ai_model,
                        language_mode=lang_mode,
                    )

                pop_subtitles = chunk_cues_for_reels(seg_cues, max_words=3, color=tmpl.subtitle_color, max_cues=None, max_chars=18)
                if mode_clean == "full_caption" and not pop_subtitles:
                    raise RuntimeError(
                        "No captions could be generated for this video (YouTube had no VTT subtitles and offline "
                        "Whisper model failed to load). Please retry — ClipForge now bundles the offline Whisper model."
                    )
                self._log(job_id, f"{label_noun} #{idx}: Generated {len(pop_subtitles)} voice-synced captions.")
                write_srt_file(pop_subtitles, out_srt)

                render_vertical_clip(
                    input_video=render_input,
                    output_video=out_mp4,
                    header_top=plan["header_top"],
                    header_main=plan["header_main"],
                    template_id=template_id,
                    preset=preset_obj,
                    subtitles=pop_subtitles,
                    bg_music_path=bg_music_path or None,
                    bg_music_volume=bg_music_volume,
                    mute_original_audio=mute_original_audio,
                    progress_cb=lambda p, m, i=idx, ln=label_noun: _item_pct(
                        f"Rendering {ln} {i}/{target_total}",
                        0.65 + (p / 100.0) * 0.35,
                        f"{ln} #{i}: {m}",
                    ),
                )
                extract_thumbnail(out_mp4, out_jpg, at_sec=min(2.0, max(0.2, clip_dur / 3.0)))
                write_post_pack_markdown(plan, out_mp4, out_pack)

                clip_id = f"{job_id}_c{idx:02d}"
                transcript_preview = " ".join(c.text for c in pop_subtitles[:8])
                record = {
                    "id": clip_id,
                    "job_id": job_id,
                    "mode": mode_clean,
                    "part_label": plan.get("part_label", ""),
                    "clip_index": idx,
                    "is_draft": bool(save_as_draft),
                    "title": plan["youtube_title"],
                    "hook": plan["hook"],
                    "template_id": template_id,
                    "template_name": tmpl.name,
                    "category": category,
                    "caption_language_mode": lang_mode,
                    "source_raw_path": str(render_input),
                    "bg_music_path": bg_music_path,
                    "bg_music_volume": bg_music_volume,
                    "ai_engine_used": engine_used,
                    "duration_sec": round(clip_dur, 1),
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
                    "upload_banner": "Draft — Ready to Review & Post" if save_as_draft else "Ready on local disk",
                    "uploads": {},
                    "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                }
                self.storage.upsert_clip(record)
                created_ids.append(clip_id)

                if save_as_draft and settings.get("webhook_url"):
                    emit_webhook_event(settings["webhook_url"], "draft_ready", {"clip_id": clip_id, "title": record["title"], "mode": mode_clean})

                # INSTANT CLIP/PART #1 SILENT BACKGROUND AUTO-UPLOAD
                if idx == 1 and auto_upload_first and not save_as_draft:
                    target_plats = settings.get("auto_upload_platforms") or ["youtube", "tiktok", "instagram", "facebook"]
                    connected = [p for p in target_plats if is_platform_connected(settings["sessions_dir"], p)]
                    if connected:
                        self._log(job_id, f"🚀 {label_noun} #1 ready — auto-uploading silently in background to {', '.join(connected)}...")

                        def _bg_upload_first(cid=clip_id, plats=connected, ln=label_noun):
                            pub_res = publish_clip_to_platforms(self.storage, cid, plats)
                            self._log(job_id, f"{ln} #1 background upload finished: {pub_res}")

                        first_upload_thread = threading.Thread(target=_bg_upload_first, daemon=True)
                        first_upload_thread.start()
                    else:
                        self._log(job_id, "Auto-publish skipped: connect YouTube/TikTok/Instagram/Facebook accounts in Tab 4 first.")
                elif idx > 1 and auto_schedule_rest and not save_as_draft:
                    target_plats = settings.get("auto_upload_platforms") or ["youtube", "tiktok", "instagram", "facebook"]
                    connected = [p for p in target_plats if is_platform_connected(settings["sessions_dir"], p)]
                    if connected:
                        existing_posts = self.storage.list_scheduled_posts()
                        slot = assign_next_daily_slot(drip_slots, existing_posts)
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
                        scheduled_count += 1
                        self._log(job_id, f"⏰ {label_noun} #{idx} auto-scheduled for {slot} on {', '.join(connected)}.")

            self._update(job_id, created_clips=created_ids, scheduled_count=scheduled_count, progress=92)
            if first_upload_thread and first_upload_thread.is_alive():
                self._update(job_id, stage="Finishing Silent Background Upload of #1", progress=96)
                first_upload_thread.join(timeout=210)

            self._update(job_id, status="completed", stage="Completed", progress=100, live_status="Complete")
            summary_msg = (
                f"Done! Requested: {target_total} | Created: {len(created_ids)} | "
                f"Scheduled: {scheduled_count} | Engine: {engine_used}"
                + (f" | Backfill retries: {skipped_failures}" if skipped_failures else "")
            )
            self._log(job_id, summary_msg)
            self._persist_job(job_id)
            if settings.get("webhook_url"):
                emit_webhook_event(settings["webhook_url"], "job_completed", {"job_id": job_id, "created": len(created_ids), "scheduled": scheduled_count})
        except Exception as exc:
            self._log(job_id, f"Pipeline error: {exc}")
            self._update(job_id, status="failed", stage="Failed", error=str(exc), live_status=str(exc)[:180])
            self._persist_job(job_id)
