# System Architecture — ClipForge AutoPublisher

**Author:** Muhammad Mubashar ([github.com/pasha804](https://github.com/pasha804))

## End-to-End Pipeline

```mermaid
flowchart LR
    URL["Livestream VOD URL"] --> DISC["1. Discovery (yt-dlp + Comments + VTT)"]
    DISC --> PEAK["2. Excitement Scorer (subtitle_peaks.py)"]
    PEAK --> SEG["3. Surgical Segment Download"]
    SEG --> EDIT["4. 9:16 FFmpeg Studio (Facecam + Gameplay + Loudnorm)"]
    EDIT --> SEO["5. Multi-Platform SEO Pack (seo_pack.py)"]
    SEO --> PUB["6. Playwright Distribution (YouTube + TikTok + IG)"]
```

## Module Responsibilities

| Module | Purpose |
| :--- | :--- |
| `clipforge.discovery.stream_finder` | Fetches stream metadata, viewer timestamp comments, VTT captions, and surgical time-range downloads via `yt-dlp`. |
| `clipforge.discovery.subtitle_peaks` | Strips HTML tags from WebVTT files, scores excitement keywords & punctuation, and deduplicates overlapping time windows. |
| `clipforge.editor.facecam_locator` | Defines 1080p/1440p streamer facecam & gameplay crop presets (`ducky_1440p`, `ishowspeed_1080p`, etc.). |
| `clipforge.editor.renderer` | Builds complex `1080x1920` FFmpeg filter graphs with Gaussian blur backdrop, framed facecam, gameplay, timed `drawtext` captions, and EBU R128 `-14 LUFS` loudness normalization. |
| `clipforge.publisher.*` | Persistent Playwright Chromium contexts for YouTube Studio (`100% upload complete` wait guard), TikTok Studio (modal & privacy checks), and Instagram Reels (`9:16` crop enforcement). |
