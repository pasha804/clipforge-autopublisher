<div align="center">

# 🎬 ClipForge Studio & AutoPublisher v2.0

**AI Stream Clipper · 7 Viral 9:16 Templates · Free Gemini BYOK · Local Transcription · Multi-Platform Auto-Publisher (.exe + CLI)**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/Desktop%20Studio-FastAPI%20%2B%20UI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![FFmpeg](https://img.shields.io/badge/FFmpeg-7%20Viral%20Templates-007808?style=for-the-badge&logo=ffmpeg&logoColor=white)](https://ffmpeg.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B?style=for-the-badge)](LICENSE)

Built by **Muhammad Mubashar** ([github.com/pasha804](https://github.com/pasha804))

</div>

---

## 🚀 Overview

**ClipForge Studio** is a complete desktop application (`.exe`) and Python CLI suite that turns long livestreams, podcasts, or local videos into publish-ready `1080x1920` vertical reels with synchronized captions, SEO metadata, and zero-click auto-uploading to **YouTube Shorts**, **TikTok**, and **Instagram Reels**.

## ⚡ Visual Pipeline Architecture

```mermaid
flowchart LR
    SRC["YouTube VOD / Podcast / Local MP4"] --> SCAN["1. Local VTT / Faster-Whisper Transcript"]
    SCAN --> AI["2. Free Gemini API (BYOK) Picks N Viral Clips + SEO"]
    AI --> SEG["3. Surgical Segment Download (yt-dlp)"]
    SEG --> TMPL["4. 7-Template 9:16 FFmpeg Renderer + Pop Captions"]
    TMPL --> DASH["5. Local Clips Dashboard + Video Player"]
    DASH --> AUTO["6. Auto-Upload Clip 1 -> YT Shorts / TikTok / IG"]
```

## 🎨 7 Built-In Viral Templates (With Live Preview Cards)

| ID | Template Name | Visual Aesthetic & Color Palette |
| :--- | :--- | :--- |
| `split_stack` | **Split Stack Pro** | Obsidian & Electric Amber (`#FACC15`) — Facecam top + Gameplay bottom |
| `hook_card` | **Viral Hook Card** | Deep Slate & Alert Crimson (`#EF4444`) — Story header + Center action |
| `neon_bubble` | **Neon Face Bubble** | Cyan & Violet Gaming Glow (`#22D3EE` / `#A855F7`) — Corner cam bubble |
| `podcast_studio` | **Podcast Studio Gold** | Emerald & Champagne Gold (`#10B981` / `#FBBF24`) — Executive talking-head |
| `breaking_news` | **Breaking News Alert** | Broadcast Crimson & Stark White (`#DC2626`) — Live ticker & headline |
| `cinematic_noir` | **Cinematic Dark Luxury** | Obsidian & Brushed Gold (`#D4AF37`) — Widescreen cinematic cut |
| `cyber_gamer` | **Cyber Gamer HUD** | Deep Navy, Cyan & Hot Magenta (`#06B6D4` / `#EC4899`) — Esports HUD |

## ✨ Core Desktop App Features

- **Bring Your Own Free Gemini API Key (BYOK):** Compresses long transcripts locally so an entire multi-hour stream fits in **1 Gemini Flash request**, with automatic local heuristic fallback.
- **Mandatory Per-Clip Transcription:** Every clip extracts VTT captions or runs offline `faster-whisper` transcription, burns synchronized word-chunked captions directly into the video, and exports `.srt` + `.POST_PACK.md`.
- **Auto-Upload & Dashboard Verification:** Saves clips locally inside `ClipForgeData/clips/` and automatically publishes the first clip to connected YouTube, TikTok, or Instagram sessions — marking uploaded items with **`Uploaded — This clip has been uploaded`**.
- **Standalone Windows `.exe` Builder:** Run `python build_exe.py` to package `ClipForgeStudio.exe` with bundled `ffmpeg.exe`, `ffprobe.exe`, `yt-dlp.exe`, and template preview assets.

## 🛠️ Quick Start

```bash
git clone https://github.com/pasha804/clipforge-autopublisher.git
cd clipforge-autopublisher
pip install -r requirements.txt
playwright install chromium

# Launch Desktop Studio UI
PYTHONPATH=src python -m clipforge.desktop_entry

# Or Build Standalone Windows .exe
python build_exe.py
```

See [docs/SETUP.md](docs/SETUP.md) for CLI commands and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for internals.

## 📄 License

Licensed under the **MIT License** — Copyright (c) 2026 **Muhammad Mubashar**. See [LICENSE](LICENSE).
