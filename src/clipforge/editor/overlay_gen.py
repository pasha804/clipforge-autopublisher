"""Designer-grade 1080x1920 RGBA Pillow template overlays for FFmpeg video compositing."""

import math
from pathlib import Path
import textwrap
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .templates import ViralTemplate


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _load_display_font(size: int, style: str = "black"):
    paths = {
        "black": [
            r"C:\Windows\Fonts\seguibl.ttf",
            r"C:\Windows\Fonts\impact.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
        "bold": [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
        "condensed": [
            r"C:\Windows\Fonts\impact.ttf",
            r"C:\Windows\Fonts\bahnschrift.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
        "serif": [
            r"C:\Windows\Fonts\georgiab.ttf",
            r"C:\Windows\Fonts\georgia.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        ],
        "mono": [
            r"C:\Windows\Fonts\consolab.ttf",
            r"C:\Windows\Fonts\consola.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        ],
    }
    for p in paths.get(style, paths["black"]):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _draw_soft_top_scrim(canvas: Image.Image, height_px: int = 520, max_alpha: int = 215) -> None:
    """Smooth transparent top vignette gradient (zero harsh hard bars or boxes)."""
    scrim = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(scrim)
    for y in range(height_px):
        t = y / max(1, height_px - 1)
        alpha = int(max_alpha * ((1.0 - t) ** 1.45))
        d.line([(0, y), (canvas.width, y)], fill=(6, 9, 14, alpha))
    canvas.alpha_composite(scrim)


def _draw_soft_bottom_scrim(canvas: Image.Image, height_px: int = 540, max_alpha: int = 210) -> None:
    """Smooth transparent bottom vignette so viral captions pop cleanly."""
    scrim = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(scrim)
    h = canvas.height
    for i in range(height_px):
        t = i / max(1, height_px - 1)
        alpha = int(max_alpha * (t ** 1.55))
        y = h - height_px + i
        d.line([(0, y), (canvas.width, y)], fill=(6, 9, 14, alpha))
    canvas.alpha_composite(scrim)


def _draw_headline_with_highlight(
    canvas: Image.Image,
    title: str,
    y_start: int,
    accent: tuple[int, int, int],
    highlight_fg: tuple[int, int, int] = (10, 12, 16),
    font_style: str = "black",
    font_size: int = 64,
    max_chars_per_line: int = 19,
) -> None:
    """Render bold multi-line viral headline with the final punch phrase highlighted in a sleek color pill."""
    d = ImageDraw.Draw(canvas, "RGBA")
    font = _load_display_font(font_size, font_style)
    clean_title = (title or "VIRAL MOMENT").strip()
    lines = textwrap.wrap(clean_title, width=max_chars_per_line)[:2]
    if not lines:
        lines = ["VIRAL MOMENT"]

    cx = canvas.width // 2
    line_gap = int(font_size * 1.28)

    for idx, line in enumerate(lines):
        cy = y_start + idx * line_gap
        is_last = idx == len(lines) - 1
        words = line.split()

        if is_last and len(words) >= 2:
            # Highlight last word or last 2 short words in viral color pill
            split_at = len(words) - (2 if len(words[-1]) <= 4 and len(words) >= 3 else 1)
            prefix = " ".join(words[:split_at])
            hl = " ".join(words[split_at:])

            pw = int(d.textlength(prefix + " ", font=font))
            hw = int(d.textlength(hl, font=font))
            pad_x = 22
            total_w = pw + hw + pad_x * 2
            x0 = cx - total_w // 2

            # Drop shadow + crisp white prefix
            d.text((x0 + 4, cy + 5), prefix, fill=(0, 0, 0, 190), font=font, anchor="lm")
            d.text(
                (x0, cy),
                prefix,
                fill=(255, 255, 255, 255),
                font=font,
                anchor="lm",
                stroke_width=4,
                stroke_fill=(0, 0, 0, 240),
            )
            px0 = x0 + pw - 4
            px1 = px0 + hw + pad_x * 2
            py0 = cy - int(font_size * 0.62)
            py1 = cy + int(font_size * 0.60)
            d.rounded_rectangle([px0, py0, px1, py1], radius=16, fill=(*accent, 255))
            d.text(((px0 + px1) // 2, cy), hl, fill=(*highlight_fg, 255), font=font, anchor="mm")
        elif is_last:
            hw = int(d.textlength(line, font=font))
            px0 = cx - hw // 2 - 24
            px1 = cx + hw // 2 + 24
            py0 = cy - int(font_size * 0.62)
            py1 = cy + int(font_size * 0.60)
            d.rounded_rectangle([px0, py0, px1, py1], radius=16, fill=(*accent, 255))
            d.text((cx, cy), line, fill=(*highlight_fg, 255), font=font, anchor="mm")
        else:
            d.text((cx + 4, cy + 5), line, fill=(0, 0, 0, 195), font=font, anchor="mm")
            d.text(
                (cx, cy),
                line,
                fill=(255, 255, 255, 255),
                font=font,
                anchor="mm",
                stroke_width=4,
                stroke_fill=(0, 0, 0, 245),
            )


def render_clip_overlay_png(
    tmpl: ViralTemplate,
    header_top: str,
    header_main: str,
    out_png: Path | str,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Create a borderless, designer-grade 1080x1920 RGBA overlay PNG matching the chosen template."""
    accent = _hex_to_rgb(tmpl.accent_hex)
    secondary = _hex_to_rgb(tmpl.secondary_hex)
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    _draw_soft_top_scrim(canvas, height_px=520, max_alpha=215)
    _draw_soft_bottom_scrim(canvas, height_px=520, max_alpha=205)

    # Subtle ambient color bloom behind top header (zero boxy borders)
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([180, -80, width - 180, 360], fill=(*accent, 48))
    glow = glow.filter(ImageFilter.GaussianBlur(75))
    canvas.alpha_composite(glow)

    d = ImageDraw.Draw(canvas, "RGBA")
    cx = width // 2
    tag_text = (header_top or tmpl.header_label).strip().upper()[:38]
    main_text = (header_main or tmpl.name).strip().upper()[:42]

    mode = tmpl.layout_mode
    if mode == "card":
        # Clean elevated white/cream viral hook card at top (Opus/TikTok story card style)
        card_box = [58, 72, width - 58, 370]
        d.rounded_rectangle(card_box, radius=32, fill=(248, 250, 252, 248))
        # Crimson tag pill inside top-left
        f_pill = _load_display_font(24, "black")
        pw = int(d.textlength(tmpl.header_label, font=f_pill)) + 44
        d.rounded_rectangle([94, 102, 94 + pw, 148], radius=12, fill=(*accent, 255))
        d.text((94 + pw // 2, 125), tmpl.header_label, fill=(255, 255, 255, 255), font=f_pill, anchor="mm")
        d.text((width - 94, 125), tag_text[:24], fill=(100, 116, 139, 255), font=_load_display_font(22, "bold"), anchor="rm")
        # Bold dark headline wrapped cleanly inside card
        f_card = _load_display_font(54, "black")
        wrapped = textwrap.wrap(main_text, width=22)[:2]
        for idx, line in enumerate(wrapped):
            col = (15, 23, 42, 255) if idx == 0 else (*accent, 255)
            d.text((94, 212 + idx * 72), line, fill=col, font=f_card, anchor="lm")

    elif mode == "news":
        # Authentic broadcast top crimson bar + live dot + lower-third ticker
        d.rectangle([0, 0, width, 12], fill=(*accent, 255))
        f_live = _load_display_font(26, "black")
        d.rounded_rectangle([54, 72, 340, 126], radius=10, fill=(*accent, 255))
        d.ellipse([76, 89, 96, 109], fill=(255, 255, 255, 255))
        d.text((214, 99), "LIVE · BREAKING", fill=(255, 255, 255, 255), font=f_live, anchor="mm")
        d.text((width - 54, 99), tag_text[:26], fill=(226, 232, 240, 235), font=_load_display_font(24, "mono"), anchor="rm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=215, accent=accent, highlight_fg=(255, 255, 255), font_style="condensed", font_size=68
        )
        # Sleek lower-third breaking ticker cleanly below 16:9 video
        d.rectangle([0, 1280, width, 1344], fill=(*accent, 240))
        d.rectangle([0, 1280, 225, 1344], fill=(255, 255, 255, 255))
        d.text((112, 1312), "ALERT", fill=(*accent, 255), font=_load_display_font(30, "black"), anchor="mm")
        d.text((250, 1312), "HIGHLIGHT CLIP  •  WATCH TILL THE END", fill=(255, 255, 255, 255), font=_load_display_font(26, "bold"), anchor="lm")

    elif mode == "cinematic":
        # Refined luxury editorial serif title + hairline gold rule + cinema 4K marker
        f_kicker = _load_display_font(24, "bold")
        spaced = "  ".join(list(tmpl.header_label))
        d.text((cx, 118), spaced, fill=(*accent, 235), font=f_kicker, anchor="mm")
        d.line([(290, 148), (width - 290, 148)], fill=(*accent, 165), width=2)
        _draw_headline_with_highlight(
            canvas, main_text, y_start=225, accent=accent, highlight_fg=(10, 10, 12), font_style="serif", font_size=58
        )
        d.text((54, 1848), "● REC  4K", fill=(*accent, 190), font=_load_display_font(22, "mono"), anchor="lm")
        d.text((width - 54, 1848), tag_text[:26], fill=(220, 226, 236, 175), font=_load_display_font(22, "mono"), anchor="rm")

    elif mode == "podcast":
        # Executive Emerald & Champagne Gold Pill + Bold Highlight Headline + Subtle Waveform Accent
        f_pill = _load_display_font(24, "bold")
        tw = int(d.textlength(tag_text, font=f_pill)) + 56
        d.rounded_rectangle([cx - tw // 2, 84, cx + tw // 2, 136], radius=26, fill=(10, 44, 36, 235), outline=(*accent, 210), width=2)
        d.text((cx, 110), tag_text, fill=(236, 253, 245, 255), font=f_pill, anchor="mm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=218, accent=secondary, highlight_fg=(10, 14, 18), font_style="black", font_size=62
        )
        # Subtle decorative champagne/emerald waveform accent cleanly under the 16:9 clip
        wave_y = 1304
        for i, wx in enumerate(range(240, width - 240, 20)):
            amp = int(8 + abs(math.sin(i * 0.6) * 18) + (i % 3) * 3)
            col = secondary if (i % 4 == 0) else accent
            d.rounded_rectangle([wx, wave_y - amp, wx + 8, wave_y + amp], radius=4, fill=(*col, 195))

    elif mode == "cyber":
        # Esports Cyber Telemetry Pill + Electric Cyan / Hot Magenta Headline
        f_mono = _load_display_font(24, "mono")
        tw = int(d.textlength(f"PRO PLAY // {tag_text[:20]}", font=f_mono)) + 56
        d.rounded_rectangle([cx - tw // 2, 74, cx + tw // 2, 124], radius=14, fill=(8, 16, 34, 225), outline=(*accent, 210), width=2)
        d.text((cx, 99), f"PRO PLAY // {tag_text[:20]}", fill=(*secondary, 255), font=f_mono, anchor="mm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=186, accent=accent, highlight_fg=(6, 10, 20), font_style="black", font_size=56
        )

    else:
        # split_stack / neon_bubble: Punchy creator pill + bold yellow highlight headline
        f_pill = _load_display_font(24, "black")
        tw = int(d.textlength(tag_text, font=f_pill)) + 56
        d.rounded_rectangle([cx - tw // 2, 78, cx + tw // 2, 128], radius=25, fill=(14, 18, 28, 220), outline=(*accent, 195), width=2)
        d.text((cx, 103), tag_text, fill=(248, 250, 252, 255), font=f_pill, anchor="mm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=204, accent=accent, highlight_fg=(10, 12, 16), font_style="black", font_size=60
        )

    dest = Path(out_png)
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, format="PNG")
    return dest
