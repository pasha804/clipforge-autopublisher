"""Agency-grade 1080x1920 RGBA Pillow template overlays for viral 9:16 video compositing."""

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


def _add_radial_bloom(canvas: Image.Image, bbox: list[int], color: tuple[int, int, int], alpha: int = 80, blur: int = 90) -> None:
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse(bbox, fill=(*color, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    canvas.alpha_composite(layer)


def _draw_soft_stage_backdrop(
    canvas: Image.Image,
    accent: tuple[int, int, int],
    secondary: tuple[int, int, int],
    mode: str,
) -> None:
    """Create rich atmospheric studio depth in top/bottom zones while keeping center video crystal-clear."""
    w, h = canvas.size
    # Top smooth translucent vignette (y=0..635)
    scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)
    for y in range(635):
        t = y / 634.0
        alpha = int(218 * ((1.0 - t) ** 1.15))
        sd.line([(0, y), (w, y)], fill=(7, 10, 16, alpha))
    # Bottom smooth translucent vignette (y=1285..1920)
    for i in range(635):
        t = i / 634.0
        alpha = int(225 * (t ** 1.15))
        y = h - 635 + i
        sd.line([(0, y), (w, y)], fill=(7, 10, 16, alpha))
    canvas.alpha_composite(scrim)

    # Rich studio lighting blooms (no dead pitch-black space, zero ugly boxes!)
    _add_radial_bloom(canvas, [-120, -140, 620, 440], accent, alpha=88, blur=105)
    _add_radial_bloom(canvas, [480, -80, w + 140, 480], secondary, alpha=72, blur=105)
    _add_radial_bloom(canvas, [140, 1460, w - 140, h + 160], accent, alpha=68, blur=115)

    # Template-specific subtle background studio texture strictly outside the center video window
    tex = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(tex)
    if mode == "podcast":
        # Subtle warm studio acoustic slats & tungsten bokeh orbs in top & bottom stage
        for sx in range(28, w, 44):
            td.rectangle([sx, 0, sx + 12, 620], fill=(255, 255, 255, 10))
            td.rectangle([sx, 1295, sx + 12, h], fill=(255, 255, 255, 9))
        for bx, by, br, col in [(135, 470, 52, secondary), (940, 430, 64, accent), (150, 1730, 58, accent), (930, 1680, 48, secondary)]:
            _add_radial_bloom(canvas, [bx - br, by - br, bx + br, by + br], col, alpha=58, blur=32)
    elif mode == "cyber":
        # Subtle esports HUD diagonal corner ticks & grid dots
        for gx in range(40, w, 72):
            for gy in (48, 560, 1340, 1840):
                td.ellipse([gx - 2, gy - 2, gx + 2, gy + 2], fill=(*accent, 55))
    elif mode == "cinematic":
        # Subtle golden lens flare streak across top & bottom letterbox
        _add_radial_bloom(canvas, [220, 510, w - 220, 620], accent, alpha=52, blur=48)
    canvas.alpha_composite(tex)

    # Razor-thin soft luminous light-catch accent at top & bottom of 16:9 center stage (NOT a boxy outline!)
    if mode not in {"split", "cyber", "bubble"}:
        ld = ImageDraw.Draw(canvas, "RGBA")
        # Soft center video elevation glow (subtle hairline light edge)
        ld.rectangle([0, 654, w, 656], fill=(*accent, 115))
        ld.rectangle([0, 1264, w, 1266], fill=(*secondary, 95))


def _draw_headline_with_highlight(
    canvas: Image.Image,
    title: str,
    y_start: int,
    accent: tuple[int, int, int],
    highlight_fg: tuple[int, int, int] = (10, 12, 16),
    font_style: str = "black",
    font_size: int = 72,
    max_chars_per_line: int = 17,
) -> None:
    """Render bold multi-line viral agency headline with glowing highlight pill on the punch word."""
    d = ImageDraw.Draw(canvas, "RGBA")
    font = _load_display_font(font_size, font_style)
    clean_title = (title or "VIRAL MOMENT").strip()
    lines = textwrap.wrap(clean_title, width=max_chars_per_line)[:2]
    if not lines:
        lines = ["VIRAL MOMENT"]

    cx = canvas.width // 2
    line_gap = int(font_size * 1.26)

    for idx, line in enumerate(lines):
        cy = y_start + idx * line_gap
        is_last = idx == len(lines) - 1
        words = line.split()

        if is_last and len(words) >= 2:
            split_at = len(words) - (2 if len(words[-1]) <= 4 and len(words) >= 3 else 1)
            prefix = " ".join(words[:split_at])
            hl = " ".join(words[split_at:])

            pw = int(d.textlength(prefix + " ", font=font))
            hw = int(d.textlength(hl, font=font))
            pad_x = 26
            total_w = pw + hw + pad_x * 2
            x0 = cx - total_w // 2

            d.text((x0 + 5, cy + 6), prefix, fill=(0, 0, 0, 200), font=font, anchor="lm")
            d.text(
                (x0, cy),
                prefix,
                fill=(255, 255, 255, 255),
                font=font,
                anchor="lm",
                stroke_width=5,
                stroke_fill=(0, 0, 0, 245),
            )
            px0 = x0 + pw - 4
            px1 = px0 + hw + pad_x * 2
            py0 = cy - int(font_size * 0.62)
            py1 = cy + int(font_size * 0.60)
            _add_radial_bloom(canvas, [px0 - 20, py0 - 15, px1 + 20, py1 + 15], accent, alpha=95, blur=26)
            d = ImageDraw.Draw(canvas, "RGBA")
            d.rounded_rectangle([px0, py0, px1, py1], radius=18, fill=(*accent, 255))
            d.text(((px0 + px1) // 2, cy), hl, fill=(*highlight_fg, 255), font=font, anchor="mm")
        elif is_last:
            hw = int(d.textlength(line, font=font))
            px0 = cx - hw // 2 - 28
            px1 = cx + hw // 2 + 28
            py0 = cy - int(font_size * 0.62)
            py1 = cy + int(font_size * 0.60)
            _add_radial_bloom(canvas, [px0 - 22, py0 - 16, px1 + 22, py1 + 16], accent, alpha=95, blur=26)
            d = ImageDraw.Draw(canvas, "RGBA")
            d.rounded_rectangle([px0, py0, px1, py1], radius=18, fill=(*accent, 255))
            d.text((cx, cy), line, fill=(*highlight_fg, 255), font=font, anchor="mm")
        else:
            d.text((cx + 5, cy + 6), line, fill=(0, 0, 0, 205), font=font, anchor="mm")
            d.text(
                (cx, cy),
                line,
                fill=(255, 255, 255, 255),
                font=font,
                anchor="mm",
                stroke_width=5,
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
    """Create a next-level, borderless 1080x1920 RGBA studio overlay PNG matching each viral template."""
    accent = _hex_to_rgb(tmpl.accent_hex)
    secondary = _hex_to_rgb(tmpl.secondary_hex)
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    mode = tmpl.layout_mode
    _draw_soft_stage_backdrop(canvas, accent=accent, secondary=secondary, mode=mode)

    d = ImageDraw.Draw(canvas, "RGBA")
    cx = width // 2
    tag_text = (header_top or tmpl.header_label).strip().upper()[:38]
    main_text = (header_main or tmpl.name).strip().upper()[:40]

    if mode == "card":
        # Clean elevated white/cream viral hook card with soft shadow
        shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle([54, 142, width - 54, 466], radius=34, fill=(0, 0, 0, 140))
        canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18)))
        d = ImageDraw.Draw(canvas, "RGBA")
        d.rounded_rectangle([58, 130, width - 58, 450], radius=34, fill=(248, 250, 252, 250))
        f_pill = _load_display_font(24, "black")
        pw = int(d.textlength(tmpl.header_label, font=f_pill)) + 48
        d.rounded_rectangle([94, 162, 94 + pw, 208], radius=12, fill=(*accent, 255))
        d.text((94 + pw // 2, 185), tmpl.header_label, fill=(255, 255, 255, 255), font=f_pill, anchor="mm")
        d.text((width - 94, 185), tag_text[:24], fill=(100, 116, 139, 255), font=_load_display_font(22, "bold"), anchor="rm")
        f_card = _load_display_font(56, "black")
        wrapped = textwrap.wrap(main_text, width=21)[:2]
        for idx, line in enumerate(wrapped):
            col = (15, 23, 42, 255) if idx == 0 else (*accent, 255)
            d.text((94, 276 + idx * 74), line, fill=col, font=f_card, anchor="lm")

    elif mode == "news":
        d.rectangle([0, 0, width, 14], fill=(*accent, 255))
        f_live = _load_display_font(26, "black")
        d.rounded_rectangle([54, 128, 350, 184], radius=10, fill=(*accent, 255))
        d.ellipse([78, 146, 98, 166], fill=(255, 255, 255, 255))
        d.text((220, 156), "LIVE · BREAKING", fill=(255, 255, 255, 255), font=f_live, anchor="mm")
        d.text((width - 54, 156), tag_text[:26], fill=(226, 232, 240, 235), font=_load_display_font(24, "mono"), anchor="rm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=290, accent=accent, highlight_fg=(255, 255, 255), font_style="condensed", font_size=74
        )
        d = ImageDraw.Draw(canvas, "RGBA")
        d.rectangle([0, 1272, width, 1338], fill=(*accent, 245))
        d.rectangle([0, 1272, 228, 1338], fill=(255, 255, 255, 255))
        d.text((114, 1305), "ALERT", fill=(*accent, 255), font=_load_display_font(30, "black"), anchor="mm")
        d.text((254, 1305), "HIGHLIGHT CLIP  •  WATCH TILL THE END", fill=(255, 255, 255, 255), font=_load_display_font(26, "bold"), anchor="lm")

    elif mode == "cinematic":
        f_kicker = _load_display_font(24, "bold")
        spaced = "  ".join(list(tmpl.header_label))
        d.text((cx, 178), spaced, fill=(*accent, 240), font=f_kicker, anchor="mm")
        d.line([(290, 212), (width - 290, 212)], fill=(*accent, 175), width=2)
        _draw_headline_with_highlight(
            canvas, main_text, y_start=305, accent=accent, highlight_fg=(10, 10, 12), font_style="serif", font_size=64
        )
        d = ImageDraw.Draw(canvas, "RGBA")
        d.text((54, 1848), "● REC  4K 60FPS", fill=(*accent, 200), font=_load_display_font(22, "mono"), anchor="lm")
        d.text((width - 54, 1848), tag_text[:26], fill=(220, 226, 236, 185), font=_load_display_font(22, "mono"), anchor="rm")

    elif mode == "podcast":
        # Frosted Emerald Studio Tag Pill with live pulse dot + Bold Agency Headline + Glowing Audio Spectrum
        f_pill = _load_display_font(25, "bold")
        tw = int(d.textlength(tag_text, font=f_pill)) + 86
        px0, px1 = cx - tw // 2, cx + tw // 2
        d.rounded_rectangle([px0, 152, px1, 206], radius=27, fill=(10, 44, 36, 235), outline=(*accent, 225), width=2)
        d.ellipse([px0 + 22, 171, px0 + 38, 187], fill=(*accent, 255))
        d.text((cx + 12, 179), tag_text, fill=(236, 253, 245, 255), font=f_pill, anchor="mm")

        _draw_headline_with_highlight(
            canvas, main_text, y_start=300, accent=secondary, highlight_fg=(10, 14, 18), font_style="black", font_size=72
        )

        # Glowing emerald & champagne audio equalizer cleanly below video stage
        d = ImageDraw.Draw(canvas, "RGBA")
        wave_y = 1326
        for i, wx in enumerate(range(220, width - 220, 20)):
            amp = int(8 + abs(math.sin(i * 0.58) * 24) + (i % 3) * 4)
            col = secondary if (i % 4 == 0) else accent
            d.rounded_rectangle([wx, wave_y - amp, wx + 9, wave_y + amp], radius=5, fill=(*col, 215))

    elif mode == "cyber":
        f_mono = _load_display_font(24, "mono")
        tw = int(d.textlength(f"PRO PLAY // {tag_text[:20]}", font=f_mono)) + 64
        d.rounded_rectangle([cx - tw // 2, 74, cx + tw // 2, 124], radius=14, fill=(8, 16, 34, 230), outline=(*accent, 220), width=2)
        d.text((cx, 99), f"PRO PLAY // {tag_text[:20]}", fill=(*secondary, 255), font=f_mono, anchor="mm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=186, accent=accent, highlight_fg=(6, 10, 20), font_style="black", font_size=58
        )

    else:
        f_pill = _load_display_font(24, "black")
        tw = int(d.textlength(tag_text, font=f_pill)) + 64
        d.rounded_rectangle([cx - tw // 2, 86, cx + tw // 2, 138], radius=26, fill=(14, 18, 28, 225), outline=(*accent, 210), width=2)
        d.text((cx, 112), tag_text, fill=(248, 250, 252, 255), font=f_pill, anchor="mm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=216, accent=accent, highlight_fg=(10, 12, 16), font_style="black", font_size=64
        )

    # Subtle bottom creator signature pill (clean translucent glass, zero heavy box)
    if mode != "cinematic":
        d = ImageDraw.Draw(canvas, "RGBA")
        creator_label = tag_text.split("·")[0].strip()
        sig = f"@{creator_label.lower().replace(' ', '')}  •  FOLLOW FOR MORE"
        f_sig = _load_display_font(21, "bold")
        sw = int(d.textlength(sig, font=f_sig)) + 52
        d.rounded_rectangle([cx - sw // 2, 1816, cx + sw // 2, 1860], radius=22, fill=(12, 16, 24, 165), outline=(255, 255, 255, 42), width=1)
        d.text((cx, 1838), sig, fill=(226, 232, 240, 215), font=f_sig, anchor="mm")

    dest = Path(out_png)
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, format="PNG")
    return dest
