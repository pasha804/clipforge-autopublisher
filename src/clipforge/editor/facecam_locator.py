"""Facecam and gameplay crop region definitions and preset loader."""

from dataclasses import dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class CropRegion:
    x: int
    y: int
    width: int
    height: int

    def to_ffmpeg_crop(self) -> str:
        return f"crop={self.width}:{self.height}:{self.x}:{self.y}"


@dataclass(frozen=True)
class FacecamPreset:
    name: str
    facecam: CropRegion
    gameplay: CropRegion
    border_color: str = "yellow"


BUILTIN_PRESETS: dict[str, FacecamPreset] = {
    "ducky_1440p": FacecamPreset(
        name="ducky_1440p",
        facecam=CropRegion(x=2135, y=260, width=420, height=420),
        gameplay=CropRegion(x=100, y=100, width=1920, height=1300),
    ),
    "ishowspeed_1080p": FacecamPreset(
        name="ishowspeed_1080p",
        facecam=CropRegion(x=0, y=520, width=680, height=560),
        gameplay=CropRegion(x=0, y=0, width=1920, height=1080),
    ),
    "generic_1080p_topright": FacecamPreset(
        name="generic_1080p_topright",
        facecam=CropRegion(x=1480, y=40, width=400, height=340),
        gameplay=CropRegion(x=0, y=0, width=1920, height=1080),
    ),
}


def load_preset(name: str, presets_file: Path | str | None = None) -> FacecamPreset:
    """Resolve a preset by name from an optional JSON file or built-in defaults."""
    if presets_file:
        path = Path(presets_file)
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if name in data:
                entry = data[name]
                return FacecamPreset(
                    name=name,
                    facecam=CropRegion(**entry["facecam"]),
                    gameplay=CropRegion(**entry["gameplay"]),
                    border_color=entry.get("border_color", "yellow"),
                )
    if name in BUILTIN_PRESETS:
        return BUILTIN_PRESETS[name]
    raise KeyError(f"Unknown facecam preset: {name}")
