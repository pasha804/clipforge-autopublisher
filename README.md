<div align="center">

# 🎬 ClipForge AutoPublisher

**Autonomous Livestream Highlight Discovery, 9:16 Vertical Video Studio & Multi-Platform Social Distribution Engine**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![Playwright](https://img.shields.io/badge/Playwright-Automation-2EAD33?style=for-the-badge&logo=playwright&logoColor=white)](https://playwright.dev)
[![FFmpeg](https://img.shields.io/badge/FFmpeg-9%3A16%20Studio-007808?style=for-the-badge&logo=ffmpeg&logoColor=white)](https://ffmpeg.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B?style=for-the-badge)](LICENSE)

Built by **Muhammad Mubashar** ([github.com/pasha804](https://github.com/pasha804))

</div>

---

## 🚀 Overview

**ClipForge AutoPublisher** turns multi-hour gaming livestreams and VODs into publish-ready `1080x1920` vertical short-form clips and distributes them across **YouTube Shorts**, **TikTok**, and **Instagram Reels** — with zero cloud SaaS fees and full local privacy.

## ⚡ Visual Pipeline Architecture

```mermaid
flowchart LR
    VOD["Livestream / VOD URL"] --> DISC["1. VTT & Comment Peak Discovery"]
    DISC --> DL["2. Surgical Time-Range Download (yt-dlp)"]
    DL --> RENDER["3. FFmpeg 9:16 Split-Screen + Subtitles + Loudnorm"]
    RENDER --> SEO["4. Multi-Platform SEO & Hashtag Generator"]
    SEO --> YT["YouTube Shorts (100% Upload Guard)"]
    SEO --> TT["TikTok Studio (Modal & Privacy Check)"]
    SEO --> IG["Instagram Reels (9:16 Crop Flow)"]
```

## ✨ Key Capabilities

- **Zero Full-Stream Downloads:** Scans WebVTT auto-captions and top viewer timestamp comments via `yt-dlp`, then downloads only the target 45–60 second clip window.
- **9:16 Vertical FFmpeg Studio:** Extracts streamer facecam and gameplay independently using configurable crop presets, layers them over a Gaussian-blurred canvas with neon framing, timed `drawtext` captions, and `-14 LUFS` broadcast loudness normalization.
- **Resilient Playwright Publishing:** Uses persistent local browser profiles (`sessions/`, git-ignored) with explicit upload-completion polling (`Upload complete`, enabled `Post` state checks, modal handling, and live screenshot verification).
- **Automated SEO Pack Generator:** Produces platform-tailored YouTube titles (`<=100` chars), descriptions, TikTok captions, and Instagram Reels hashtag packs (`POST_PACK.md`).

## 📂 Project Structure

```text
clipforge-autopublisher/
├── .github/workflows/ci.yml      # Automated CI unit test suite
├── src/clipforge/
│   ├── discovery/                # Stream metadata, comment & VTT peak scoring
│   ├── editor/                   # Facecam crop presets & FFmpeg 9:16 renderer
│   └── publisher/                # YouTube Shorts, TikTok, IG Reels & SEO pack
├── examples/presets.example.json # Streamer crop presets
├── scripts/                      # Windows .bat quick launchers
├── tests/                        # Unit tests (VTT parser, FFmpeg filter graph, SEO/CLI)
└── docs/                         # Architecture & setup guides
```

## 🛠️ Quick Start

See [docs/SETUP.md](docs/SETUP.md) for installation, one-time session connection, and CLI usage, or [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for system internals.

## 📄 License

Licensed under the **MIT License** — Copyright (c) 2026 **Muhammad Mubashar**. See [LICENSE](LICENSE).
