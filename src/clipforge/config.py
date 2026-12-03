"""Configuration loader for ClipForge AutoPublisher."""

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class ClipForgeConfig:
    """Runtime paths and encoding defaults resolved relative to project or env."""

    base_dir: Path
    output_dir: Path
    sessions_dir: Path
    headless: bool = False
    default_crf: int = 19
    audio_lufs: int = -14

    @classmethod
    def from_env(cls, base_dir: Path | None = None) -> "ClipForgeConfig":
        root = (base_dir or Path.cwd()).resolve()
        output_dir = Path(os.environ.get("CLIPFORGE_OUTPUT_DIR", str(root / "output"))).resolve()
        sessions_dir = Path(os.environ.get("CLIPFORGE_SESSIONS_DIR", str(root / "sessions"))).resolve()
        headless = os.environ.get("CLIPFORGE_HEADLESS", "false").strip().lower() in {"1", "true", "yes"}
        default_crf = int(os.environ.get("CLIPFORGE_DEFAULT_CRF", "19"))
        audio_lufs = int(os.environ.get("CLIPFORGE_AUDIO_LUFS", "-14"))
        return cls(
            base_dir=root,
            output_dir=output_dir,
            sessions_dir=sessions_dir,
            headless=headless,
            default_crf=default_crf,
            audio_lufs=audio_lufs,
        )
