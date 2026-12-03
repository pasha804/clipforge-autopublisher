# Setup & Usage Guide

## 1. Prerequisites
- Python **3.10+**
- **FFmpeg** installed on system `PATH` (`winget install Gyan.FFmpeg` on Windows or `brew install ffmpeg` on macOS)
- Playwright Chromium browser binaries

## 2. Installation

```bash
git clone https://github.com/pasha804/clipforge-autopublisher.git
cd clipforge-autopublisher
pip install -e .
playwright install chromium
```

## 3. Connect Social Accounts (One-Time Local Session)
Browser profiles are saved locally in `./sessions/` and are strictly excluded from Git via `.gitignore`.

```bash
clipforge connect --platform all
```

## 4. Discover Viral Moments from Any Livestream

```bash
clipforge discover --url "https://www.youtube.com/live/jvJarXNYFFo"
```

## 5. Render a 9:16 Vertical Clip

```bash
clipforge render \
  --url "https://www.youtube.com/live/jvJarXNYFFo" \
  --start "00:07:58" \
  --end "00:08:55" \
  --preset ducky_1440p \
  --header-top "GTA 6 LIVE MOMENT" \
  --header-main "POLICE CHASE CHAOS!!" \
  --out-video "output/viral_clip.mp4"
```

## 6. Auto-Publish Across Platforms

```bash
clipforge publish \
  --video "output/viral_clip.mp4" \
  --streamer "Ducky Bhai" \
  --game "GTA 6" \
  --hook "Wait for the taxi escape at the end!" \
  --platform all
```
