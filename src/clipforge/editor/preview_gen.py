"""Generate visual 9:16 demo preview cards for all 7 ClipForge templates."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from .templates import ViralTemplate, list_templates


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _load_font(size: int, bold: bool = False):
    candidates = [
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def render_template_preview(tmpl: ViralTemplate, out_file: Path, width: int = 360, height: int = 640) -> Path:
    """Render a crisp 9:16 visual mockup preview card for UI template selection."""
    bg = _hex_to_rgb(tmpl.bg_hex)
    accent = _hex_to_rgb(tmpl.accent_hex)
    secondary = _hex_to_rgb(tmpl.secondary_hex)

    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    # Subtle background gradient bands
    for y in range(0, height, 4):
        shade = tuple(max(0, min(255, int(c + (y / height) * 14))) for c in bg)
        draw.line([(0, y), (width, y)], fill=shade, width=4)

    font_tag = _load_font(15, bold=True)
    font_title = _load_font(22, bold=True)
    font_sub = _load_font(20, bold=True)
    font_small = _load_font(13, bold=False)

    # Top Header Box
    draw.rectangle([18, 22, width - 18, 92], fill=(12, 16, 24), outline=accent, width=2)
    draw.text((width // 2, 42), tmpl.header_label, fill=secondary, font=font_tag, anchor="mm")
    draw.text((width // 2, 70), tmpl.name.upper(), fill=accent, font=font_title, anchor="mm")

    # Layout-specific visual zones
    if tmpl.layout_mode in {"split", "cyber"}:
        # Facecam top + Gameplay bottom
        draw.rectangle([62, 110, width - 62, 305], fill=(24, 32, 46), outline=accent, width=3)
        draw.ellipse([width // 2 - 36, 148, width // 2 + 36, 220], fill=(45, 58, 78), outline=secondary, width=2)
        draw.text((width // 2, 265), "SPEAKER / FACECAM", fill=secondary, font=font_small, anchor="mm")
        draw.rectangle([16, 322, width - 16, 512], fill=(20, 26, 38), outline=secondary if tmpl.layout_mode == "cyber" else accent, width=2)
        draw.text((width // 2, 415), "GAMEPLAY / MAIN ACTION", fill=(180, 195, 215), font=font_tag, anchor="mm")
    elif tmpl.layout_mode == "bubble":
        draw.rectangle([16, 110, width - 16, 512], fill=(22, 30, 44), outline=accent, width=2)
        draw.text((width // 2, 280), "FULL-SCREEN 9:16 GAMEPLAY", fill=(185, 200, 220), font=font_tag, anchor="mm")
        draw.ellipse([width - 135, 370, width - 30, 475], fill=(32, 42, 60), outline=secondary, width=3)
        draw.text((width - 82, 422), "CAM", fill=secondary, font=font_small, anchor="mm")
    elif tmpl.layout_mode == "news":
        draw.rectangle([18, 22, 150, 50], fill=accent)
        draw.text((84, 36), "LIVE BREAKING", fill=(255, 255, 255), font=font_small, anchor="mm")
        draw.rectangle([16, 112, width - 16, 480], fill=(24, 24, 29), outline=(80, 80, 90), width=2)
        draw.text((width // 2, 295), "16:9 / 9:16 FEATURED CLIP", fill=(220, 220, 230), font=font_tag, anchor="mm")
        draw.rectangle([16, 486, width - 16, 514], fill=accent)
        draw.text((width // 2, 500), "TICKER: VIRAL UPDATE JUST DROPPED", fill=(255, 255, 255), font=font_small, anchor="mm")
    elif tmpl.layout_mode == "cinematic":
        draw.rectangle([14, 165, width - 14, 445], fill=(22, 25, 34), outline=accent, width=2)
        draw.text((width // 2, 305), "CINEMATIC WIDESCREEN CUT", fill=secondary, font=font_tag, anchor="mm")
    else:
        # podcast / card
        draw.rectangle([18, 115, width - 18, 495], fill=(20, 28, 34), outline=accent, width=3)
        draw.ellipse([width // 2 - 48, 185, width // 2 + 48, 281], fill=(38, 52, 62), outline=secondary, width=2)
        draw.text((width // 2, 335), "SPEAKER / PODCAST / STORY", fill=secondary, font=font_tag, anchor="mm")
        # Audio bar visual for podcast
        for idx, x in enumerate(range(85, width - 85, 16)):
            bar_h = 14 + ((idx * 17) % 34)
            draw.rectangle([x, 420 - bar_h // 2, x + 8, 420 + bar_h // 2], fill=accent)

    # Subtitle Bar Preview (Mandatory Transcription Layer)
    draw.rectangle([32, 526, width - 32, 574], fill=(10, 12, 16), outline=accent, width=2)
    draw.text((width // 2, 550), "TIMED AI CAPTIONS", fill=accent, font=font_sub, anchor="mm")

    # Footer CTA
    draw.rectangle([48, 590, width - 48, 622], fill=(15, 20, 28), outline=(70, 82, 100), width=1)
    draw.text((width // 2, 606), "ClipForge Auto-Sync + SEO", fill=(200, 210, 225), font=font_small, anchor="mm")

    out_file.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_file, format="PNG")
    return out_file


def generate_all_previews(out_dir: Path | str) -> list[Path]:
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    generated = []
    for tmpl in list_templates():
        generated.append(render_template_preview(tmpl, dest / f"{tmpl.id}.png"))
    return generated
