"""Agency-grade 1080x1920 RGBA Pillow template overlays for all 7 viral 9:16 video templates."""

import math
from pathlib import Path
import textwrap
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .templates import ViralTemplate

# Shared geometry for neon_bubble circular facecam (kept in sync with renderer.py)
BUBBLE_X = 730
BUBBLE_Y = 1040
BUBBLE_SIZE = 300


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


def render_circle_mask_png(size: int, out_png: Path | str) -> Path:
    """Create a smooth antialiased circular grayscale mask PNG for FFmpeg alphamerge."""
    ss = 4
    big = Image.new("L", (size * ss, size * ss), 0)
    ImageDraw.Draw(big).ellipse([ss, ss, size * ss - ss, size * ss - ss], fill=255)
    mask = big.resize((size, size), Image.Resampling.LANCZOS)
    dest = Path(out_png)
    dest.parent.mkdir(parents=True, exist_ok=True)
    mask.save(dest, format="PNG")
    return dest


def _draw_soft_stage_backdrop(
    canvas: Image.Image,
    accent: tuple[int, int, int],
    secondary: tuple[int, int, int],
    mode: str,
) -> None:
    """Create rich atmospheric studio depth in top/bottom zones while keeping video crystal-clear."""
    w, h = canvas.size
    scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)

    if mode == "bubble":
        # Full-bleed action video: keep center totally open, soft top/bottom scrims for legibility
        for y in range(420):
            t = y / 419.0
            alpha = int(205 * ((1.0 - t) ** 1.35))
            sd.line([(0, y), (w, y)], fill=(6, 10, 18, alpha))
        for i in range(520):
            t = i / 519.0
            alpha = int(215 * (t ** 1.45))
            sd.line([(0, h - 520 + i), (w, h - 520 + i)], fill=(6, 10, 18, alpha))
        canvas.alpha_composite(scrim)
        _add_radial_bloom(canvas, [-100, -120, 560, 320], accent, alpha=72, blur=95)
        _add_radial_bloom(canvas, [540, -100, w + 120, 340], secondary, alpha=62, blur=95)
        return

    if mode in {"split", "cyber"}:
        # Split layout: facecam y=250..990, gameplay y=990..1730 -> soft header & footer stage
        for y in range(270):
            t = y / 269.0
            alpha = int(232 * ((1.0 - t) ** 0.75))
            sd.line([(0, y), (w, y)], fill=(7, 10, 18, alpha))
        for i in range(260):
            t = i / 259.0
            alpha = int(235 * (t ** 0.85))
            sd.line([(0, h - 260 + i), (w, h - 260 + i)], fill=(7, 10, 18, alpha))
        canvas.alpha_composite(scrim)
        _add_radial_bloom(canvas, [-80, -120, 520, 260], accent, alpha=88, blur=85)
        _add_radial_bloom(canvas, [560, -120, w + 100, 260], secondary, alpha=78, blur=85)
        _add_radial_bloom(canvas, [180, 1680, w - 180, h + 140], accent, alpha=62, blur=90)
        return

    # Center 16:9 stage modes (podcast / card / news / cinematic)
    for y in range(640):
        t = y / 639.0
        alpha = int(222 * ((1.0 - t) ** 1.15))
        sd.line([(0, y), (w, y)], fill=(7, 10, 16, alpha))
    for i in range(640):
        t = i / 639.0
        alpha = int(228 * (t ** 1.15))
        sd.line([(0, h - 640 + i), (w, h - 640 + i)], fill=(7, 10, 16, alpha))
    canvas.alpha_composite(scrim)

    _add_radial_bloom(canvas, [-120, -140, 620, 440], accent, alpha=88, blur=105)
    _add_radial_bloom(canvas, [480, -80, w + 140, 480], secondary, alpha=70, blur=105)
    _add_radial_bloom(canvas, [140, 1460, w - 140, h + 160], accent, alpha=66, blur=115)

    tex = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(tex)
    if mode == "podcast":
        for sx in range(28, w, 44):
            td.rectangle([sx, 0, sx + 12, 620], fill=(255, 255, 255, 10))
            td.rectangle([sx, 1295, sx + 12, h], fill=(255, 255, 255, 9))
        for bx, by, br, col in [
            (135, 470, 52, secondary),
            (940, 430, 64, accent),
            (150, 1730, 58, accent),
            (930, 1680, 48, secondary),
        ]:
            _add_radial_bloom(canvas, [bx - br, by - br, bx + br, by + br], col, alpha=58, blur=32)
    elif mode == "cinematic":
        # Warm anamorphic gold lens flare streak across top & bottom letterbox
        _add_radial_bloom(canvas, [160, 595, w - 160, 675], accent, alpha=62, blur=44)
        _add_radial_bloom(canvas, [220, 1245, w - 220, 1320], accent, alpha=48, blur=44)
    elif mode == "news":
        # Subtle broadcast horizontal scanlines outside video window
        for sy in range(24, 620, 14):
            td.line([(0, sy), (w, sy)], fill=(255, 255, 255, 6), width=1)
        for sy in range(1345, h, 14):
            td.line([(0, sy), (w, sy)], fill=(255, 255, 255, 6), width=1)
    canvas.alpha_composite(tex)

    # Razor-thin luminous light-catch accent at top & bottom of 16:9 center video (borderless aesthetic)
    ld = ImageDraw.Draw(canvas, "RGBA")
    if mode == "cinematic":
        ld.rectangle([0, 655, w, 657], fill=(*accent, 145))
        ld.rectangle([0, 1263, w, 1265], fill=(*accent, 145))
    elif mode == "news":
        ld.rectangle([0, 654, w, 657], fill=(*accent, 210))
    else:
        ld.rectangle([0, 654, w, 656], fill=(*accent, 120))
        ld.rectangle([0, 1264, w, 1266], fill=(*secondary, 100))


def _draw_luminous_seam(
    canvas: Image.Image,
    y: int,
    left_color: tuple[int, int, int],
    right_color: tuple[int, int, int],
    thickness: int = 4,
) -> None:
    """Draw a sleek glowing horizontal gradient seam between split-screen zones."""
    w = canvas.width
    glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    steps = 36
    seg_w = w / steps
    for i in range(steps):
        t = i / (steps - 1)
        r = int(left_color[0] + (right_color[0] - left_color[0]) * t)
        g = int(left_color[1] + (right_color[1] - left_color[1]) * t)
        b = int(left_color[2] + (right_color[2] - left_color[2]) * t)
        x0 = int(i * seg_w)
        x1 = int((i + 1) * seg_w) + 1
        gd.rectangle([x0, y - 5, x1, y + 5], fill=(r, g, b, 145))
    canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10)))

    d = ImageDraw.Draw(canvas, "RGBA")
    for i in range(steps):
        t = i / (steps - 1)
        r = int(left_color[0] + (right_color[0] - left_color[0]) * t)
        g = int(left_color[1] + (right_color[1] - left_color[1]) * t)
        b = int(left_color[2] + (right_color[2] - left_color[2]) * t)
        x0 = int(i * seg_w)
        x1 = int((i + 1) * seg_w) + 1
        d.rectangle([x0, y - thickness // 2, x1, y + thickness // 2], fill=(r, g, b, 240))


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
    line_gap = int(font_size * 1.24)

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
            pad_x = 24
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
            py0 = cy - int(font_size * 0.60)
            py1 = cy + int(font_size * 0.58)
            _add_radial_bloom(canvas, [px0 - 20, py0 - 15, px1 + 20, py1 + 15], accent, alpha=95, blur=26)
            d = ImageDraw.Draw(canvas, "RGBA")
            d.rounded_rectangle([px0, py0, px1, py1], radius=16, fill=(*accent, 255))
            d.text(((px0 + px1) // 2, cy), hl, fill=(*highlight_fg, 255), font=font, anchor="mm")
        elif is_last:
            hw = int(d.textlength(line, font=font))
            px0 = cx - hw // 2 - 26
            px1 = cx + hw // 2 + 26
            py0 = cy - int(font_size * 0.60)
            py1 = cy + int(font_size * 0.58)
            _add_radial_bloom(canvas, [px0 - 22, py0 - 16, px1 + 22, py1 + 16], accent, alpha=95, blur=26)
            d = ImageDraw.Draw(canvas, "RGBA")
            d.rounded_rectangle([px0, py0, px1, py1], radius=16, fill=(*accent, 255))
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


def _draw_neon_bubble_ring(
    canvas: Image.Image,
    accent: tuple[int, int, int],
    secondary: tuple[int, int, int],
) -> None:
    """Draw a studio-grade dual-color glowing circular halo ring cleanly OUTSIDE the facecam bubble."""
    x0, y0 = BUBBLE_X, BUBBLE_Y
    x1, y1 = x0 + BUBBLE_SIZE, y0 + BUBBLE_SIZE

    # Pure OUTER neon halo bloom (inner face circle punched out so face stays 100% crystal-clear!)
    bloom_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(bloom_layer)
    bd.ellipse([x0 - 22, y0 - 22, x1 + 22, y1 + 22], outline=(*accent, 210), width=26)
    bd.ellipse([x0 - 14, y0 + 4, x1 + 22, y1 + 24], outline=(*secondary, 185), width=22)
    bloom_layer = bloom_layer.filter(ImageFilter.GaussianBlur(22))
    # Punch out inner face circle cleanly from the bloom
    clear_mask = Image.new("L", canvas.size, 255)
    ImageDraw.Draw(clear_mask).ellipse([x0 + 2, y0 + 2, x1 - 2, y1 - 2], fill=0)
    r, g, b, a = bloom_layer.split()
    from PIL import ImageChops
    a = ImageChops.multiply(a, clear_mask)
    bloom_layer = Image.merge("RGBA", (r, g, b, a))
    canvas.alpha_composite(bloom_layer)

    # Crisp antialiased dual-arc glowing ring (3x supersampled)
    pad = 16
    rw = BUBBLE_SIZE + pad * 2
    ss = 3
    ring_big = Image.new("RGBA", (rw * ss, rw * ss), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring_big)
    box = [pad * ss - 12, pad * ss - 12, (rw - pad) * ss + 12, (rw - pad) * ss + 12]
    rd.arc(box, 140, 340, fill=(*accent, 255), width=22)
    rd.arc(box, 335, 145, fill=(*secondary, 255), width=22)
    inner = [pad * ss + 2, pad * ss + 2, (rw - pad) * ss - 2, (rw - pad) * ss - 2]
    rd.ellipse(inner, outline=(255, 255, 255, 200), width=4)
    ring = ring_big.resize((rw, rw), Image.Resampling.LANCZOS)
    canvas.alpha_composite(ring, (x0 - pad, y0 - pad))

    # Mini floating LIVE pill tucked neatly on bottom rim of the circular cam
    d = ImageDraw.Draw(canvas, "RGBA")
    bcx = (x0 + x1) // 2
    d.rounded_rectangle([bcx - 56, y1 - 14, bcx + 56, y1 + 22], radius=18, fill=(10, 14, 24, 240), outline=(*accent, 235), width=2)
    d.ellipse([bcx - 38, y1 - 2, bcx - 26, y1 + 10], fill=(239, 68, 68, 255))
    d.text((bcx + 12, y1 + 4), "LIVE", fill=(255, 255, 255, 255), font=_load_display_font(20, "black"), anchor="mm")


def render_clip_overlay_png(
    tmpl: ViralTemplate,
    header_top: str,
    header_main: str,
    out_png: Path | str,
    width: int = 1080,
    height: int = 1920,
    no_facecam: bool = False,
) -> Path:
    """Create a next-level, commercial-grade 1080x1920 RGBA studio overlay PNG for all 10 templates."""
    accent = _hex_to_rgb(tmpl.accent_hex)
    secondary = _hex_to_rgb(tmpl.secondary_hex)
    # CRITICAL ANTI-TOFU GUARD: Pillow display fonts only carry Latin glyphs;
    # convert ANY Hindi/Urdu/Tamil/Indic script to clean Roman Urdu before drawing!
    from clipforge.discovery.roman_urdu import ensure_roman_urdu_text

    header_top = ensure_roman_urdu_text(header_top)
    header_main = ensure_roman_urdu_text(header_main)
    dest = Path(out_png)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if tmpl.layout_mode == "none":
        # Pure clean transparent overlay (zero header, zero border, zero pills!)
        Image.new("RGBA", (width, height), (0, 0, 0, 0)).save(dest, format="PNG")
        return dest

    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    mode = tmpl.layout_mode
    backdrop_mode = "podcast" if (no_facecam and mode in {"split", "cyber", "bubble"}) else mode
    _draw_soft_stage_backdrop(canvas, accent=accent, secondary=secondary, mode=backdrop_mode)

    d = ImageDraw.Draw(canvas, "RGBA")
    cx = width // 2
    tag_text = (header_top or tmpl.header_label).strip().upper()[:38]
    main_text = (header_main or tmpl.name).strip().upper()[:40]
    creator_raw = tag_text.split("·")[0].strip() or "CREATOR"
    handle_clean = "@" + "".join(ch for ch in creator_raw.lower() if ch.isalnum() or ch == "_")

    if mode == "card":
        # Viral X-Card / Hormozi Creator Story Card with verified creator avatar header
        shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle([54, 134, width - 54, 488], radius=34, fill=(0, 0, 0, 170))
        canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(22)))
        d = ImageDraw.Draw(canvas, "RGBA")
        # Render white story card with cleanly clipped top crimson accent stripe (zero corner poke-out)
        card_w, card_h = width - 112, 352
        card_img = Image.new("RGBA", (card_w, card_h), (248, 250, 252, 252))
        ImageDraw.Draw(card_img).rectangle([0, 0, card_w, 12], fill=(*accent, 255))
        card_mask = Image.new("L", (card_w, card_h), 0)
        ImageDraw.Draw(card_mask).rounded_rectangle([0, 0, card_w, card_h], radius=34, fill=255)
        canvas.paste(card_img, (56, 120), card_mask)
        d = ImageDraw.Draw(canvas, "RGBA")

        # Creator avatar monogram + verified handle row
        ax, ay = 114, 186
        d.ellipse([ax - 26, ay - 26, ax + 26, ay + 26], fill=(15, 23, 42, 255), outline=(*accent, 255), width=3)
        initial = creator_raw[0].upper() if creator_raw else "C"
        d.text((ax, ay), initial, fill=(255, 255, 255, 255), font=_load_display_font(26, "black"), anchor="mm")
        d.text((156, 174), creator_raw[:18], fill=(15, 23, 42, 255), font=_load_display_font(25, "black"), anchor="lm")
        # Verified blue check circle
        name_w = int(d.textlength(creator_raw[:18], font=_load_display_font(25, "black")))
        vx = 156 + name_w + 18
        d.ellipse([vx - 11, 163, vx + 11, 185], fill=(29, 155, 240, 255))
        d.line([(vx - 5, 174), (vx - 1, 178), (vx + 6, 169)], fill=(255, 255, 255, 255), width=3)
        d.text((156, 202), handle_clean, fill=(100, 116, 139, 255), font=_load_display_font(20, "bold"), anchor="lm")

        # Crimson urgency badge pill on top right of card
        f_pill = _load_display_font(22, "black")
        pw = int(d.textlength(tmpl.header_label, font=f_pill)) + 42
        d.rounded_rectangle([width - 88 - pw, 162, width - 88, 208], radius=14, fill=(*accent, 255))
        d.text((width - 88 - pw // 2, 185), tmpl.header_label, fill=(255, 255, 255, 255), font=f_pill, anchor="mm")

        # Punchy 2-line hook headline inside card
        f_card = _load_display_font(56, "black")
        wrapped = textwrap.wrap(main_text, width=21)[:2]
        for idx, line in enumerate(wrapped):
            col = (15, 23, 42, 255) if idx == 0 else (*accent, 255)
            d.text((90, 294 + idx * 78), line, fill=col, font=f_card, anchor="lm")

    elif mode == "news":
        # Glossy Broadcast Newsroom Header + Lower-Third Alert Strip
        d.rectangle([0, 0, width, 16], fill=(*accent, 255))
        f_live = _load_display_font(26, "black")
        d.rounded_rectangle([54, 118, 358, 174], radius=10, fill=(*accent, 255))
        d.ellipse([78, 136, 98, 156], fill=(255, 255, 255, 255))
        d.text((224, 146), "LIVE · BREAKING", fill=(255, 255, 255, 255), font=f_live, anchor="mm")

        # Broadcast right metadata pill (clean creator name, never clipped mid-word)
        f_mono = _load_display_font(22, "mono")
        meta_lbl = f"4K LIVE  •  {creator_raw[:16]}"
        mw = int(d.textlength(meta_lbl, font=f_mono)) + 36
        d.rounded_rectangle([width - 54 - mw, 122, width - 54, 170], radius=8, fill=(18, 20, 28, 220), outline=(255, 255, 255, 55), width=1)
        d.text((width - 54 - mw // 2, 146), meta_lbl, fill=(241, 245, 249, 240), font=f_mono, anchor="mm")

        _draw_headline_with_highlight(
            canvas, main_text, y_start=292, accent=accent, highlight_fg=(255, 255, 255), font_style="condensed", font_size=76
        )

        # Glossy Broadcast Lower-Third Strip seamlessly beneath 16:9 video
        d = ImageDraw.Draw(canvas, "RGBA")
        d.rectangle([0, 1266, width, 1336], fill=(185, 28, 28, 248))
        d.rectangle([0, 1266, width, 1270], fill=(255, 255, 255, 220))
        d.rectangle([0, 1266, 232, 1336], fill=(255, 255, 255, 255))
        d.text((116, 1302), "ALERT", fill=(185, 28, 28, 255), font=_load_display_font(32, "black"), anchor="mm")
        d.text(
            (258, 1302),
            "VIRAL CLIP  •  WATCH TILL THE END",
            fill=(255, 255, 255, 255),
            font=_load_display_font(27, "bold"),
            anchor="lm",
        )

    elif mode == "cinematic":
        # A24 / Netflix Dark Luxury Editorial Header + Film Metadata
        f_kicker = _load_display_font(24, "bold")
        spaced = "   ".join(list(tmpl.header_label))
        d.text((cx, 176), spaced, fill=(*accent, 245), font=f_kicker, anchor="mm")
        d.line([(250, 214), (width - 250, 214)], fill=(*accent, 185), width=2)
        d.ellipse([cx - 4, 210, cx + 4, 218], fill=(*accent, 255))

        _draw_headline_with_highlight(
            canvas, main_text, y_start=316, accent=accent, highlight_fg=(10, 10, 12), font_style="serif", font_size=64, max_chars_per_line=18
        )
        d = ImageDraw.Draw(canvas, "RGBA")
        d.text((54, 1846), "● REC  4K 24FPS", fill=(*accent, 215), font=_load_display_font(22, "mono"), anchor="lm")
        d.text((width - 54, 1846), "ISO 800  •  F/1.4", fill=(220, 226, 236, 195), font=_load_display_font(22, "mono"), anchor="rm")

    elif mode == "podcast":
        # Executive Studio Gold (Diary of a CEO / Ali Abdaal aesthetic)
        f_pill = _load_display_font(25, "bold")
        tw = int(d.textlength(tag_text, font=f_pill)) + 86
        px0, px1 = cx - tw // 2, cx + tw // 2
        d.rounded_rectangle([px0, 152, px1, 206], radius=27, fill=(10, 44, 36, 235), outline=(*accent, 225), width=2)
        d.ellipse([px0 + 22, 171, px0 + 38, 187], fill=(*accent, 255))
        d.text((cx + 12, 179), tag_text, fill=(236, 253, 245, 255), font=f_pill, anchor="mm")

        _draw_headline_with_highlight(
            canvas, main_text, y_start=304, accent=secondary, highlight_fg=(10, 14, 18), font_style="black", font_size=72
        )

        # Glowing emerald & champagne audio equalizer cleanly below video stage
        d = ImageDraw.Draw(canvas, "RGBA")
        wave_y = 1326
        for i, wx in enumerate(range(220, width - 220, 20)):
            amp = int(8 + abs(math.sin(i * 0.58) * 24) + (i % 3) * 4)
            col = secondary if (i % 4 == 0) else accent
            d.rounded_rectangle([wx, wave_y - amp, wx + 9, wave_y + amp], radius=5, fill=(*col, 220))

    elif mode == "cyber":
        # Pro Esports Broadcast HUD (Valorant VCT / Cyberpunk Split OR Clean Full-Width Gaming if no facecam)
        f_mono = _load_display_font(22, "mono")
        hud_lbl = f"PRO PLAY // 240FPS  •  {creator_raw[:14]}"
        tw = int(d.textlength(hud_lbl, font=f_mono)) + 64
        top_y = 148 if no_facecam else 46
        d.rounded_rectangle([cx - tw // 2, top_y, cx + tw // 2, top_y + 46], radius=12, fill=(8, 14, 30, 235), outline=(*accent, 230), width=2)
        d.text((cx, top_y + 23), hud_lbl, fill=(*secondary, 255), font=f_mono, anchor="mm")

        _draw_headline_with_highlight(
            canvas, main_text, y_start=(286 if no_facecam else 152), accent=accent, highlight_fg=(6, 10, 20), font_style="black", font_size=(68 if no_facecam else 56), max_chars_per_line=(18 if no_facecam else 22)
        )
        if not no_facecam:
            _draw_luminous_seam(canvas, y=990, left_color=accent, right_color=secondary, thickness=4)
            d = ImageDraw.Draw(canvas, "RGBA")
            for bx, by, dx, dy in [(28, 272, 28, 28), (width - 28, 272, -28, 28), (28, 1708, 28, -28), (width - 28, 1708, -28, -28)]:
                d.line([(bx, by), (bx + dx, by)], fill=(*accent, 210), width=4)
                d.line([(bx, by), (bx, by + dy)], fill=(*secondary, 210), width=4)

    elif mode == "bubble":
        # Full-Screen Action + Floating Circular Neon Face Bubble (auto-skips bubble ring if no facecam!)
        f_pill = _load_display_font(23, "black")
        tw = int(d.textlength(tag_text, font=f_pill)) + 74
        px0, px1 = cx - tw // 2, cx + tw // 2
        pill_y = 148 if no_facecam else 74
        d.rounded_rectangle([px0, pill_y, px1, pill_y + 50], radius=25, fill=(10, 16, 30, 225), outline=(*accent, 225), width=2)
        d.ellipse([px0 + 20, pill_y + 17, px0 + 36, pill_y + 33], fill=(*accent, 255))
        d.text((cx + 10, pill_y + 25), tag_text, fill=(248, 250, 252, 255), font=f_pill, anchor="mm")

        _draw_headline_with_highlight(
            canvas, main_text, y_start=(292 if no_facecam else 196), accent=accent, highlight_fg=(6, 12, 20), font_style="black", font_size=64, max_chars_per_line=19
        )
        if not no_facecam:
            _draw_neon_bubble_ring(canvas, accent=accent, secondary=secondary)

    elif mode == "kinetic":
        # Kinetic Bold Impact (Hormozi / Electric Lime Viral Coaching Style — zero emoji tofu!)
        f_tag = _load_display_font(24, "black")
        lbl = f"{tmpl.header_label}  •  {creator_raw[:16]}"
        tw = int(d.textlength(lbl, font=f_tag)) + 84
        px0, px1 = cx - tw // 2, cx + tw // 2
        d.rounded_rectangle([px0, 146, px1, 198], radius=14, fill=(*accent, 255))
        d.ellipse([px0 + 20, 165, px0 + 34, 179], fill=(9, 12, 10, 255))
        d.text((cx + 10, 172), lbl, fill=(9, 12, 10, 255), font=f_tag, anchor="mm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=304, accent=accent, highlight_fg=(9, 12, 10), font_style="black", font_size=74, max_chars_per_line=16
        )

    elif mode == "minimal":
        # Clean Creator Glass (Apple / Ali Abdaal / MKBHD Tech Editorial)
        glass_x0, glass_x1 = 92, width - 92
        d.rounded_rectangle([glass_x0, 146, glass_x1, 444], radius=30, fill=(20, 26, 36, 195), outline=(255, 255, 255, 58), width=2)
        f_k = _load_display_font(22, "bold")
        d.ellipse([glass_x0 + 34, 184, glass_x0 + 48, 198], fill=(*accent, 255))
        d.text((glass_x0 + 62, 191), tag_text[:30], fill=(*accent, 255), font=f_k, anchor="lm")
        d.text((glass_x1 - 34, 191), "HD · 60FPS", fill=(148, 163, 184, 210), font=_load_display_font(20, "mono"), anchor="rm")
        f_ed = _load_display_font(58, "black")
        wrapped = textwrap.wrap(main_text, width=19)[:2]
        for idx, line in enumerate(wrapped):
            d.text((glass_x0 + 36, 274 + idx * 78), line, fill=(248, 250, 252, 255), font=f_ed, anchor="lm")

    elif mode == "motivation":
        # Midnight Gold Luxe (Obsidian & Amber Motivation / Storytelling)
        f_kicker = _load_display_font(23, "bold")
        spaced = "   ".join(list(tmpl.header_label))
        d.text((cx, 164), spaced, fill=(*accent, 245), font=f_kicker, anchor="mm")
        d.line([(210, 200), (width - 210, 200)], fill=(*accent, 175), width=2)
        _draw_headline_with_highlight(
            canvas, main_text, y_start=304, accent=accent, highlight_fg=(10, 10, 12), font_style="serif", font_size=68, max_chars_per_line=17
        )
        d = ImageDraw.Draw(canvas, "RGBA")
        # Warm golden vertical quote accent markers below video
        d.line([(cx - 110, 1320), (cx + 110, 1320)], fill=(*accent, 160), width=2)
        d.ellipse([cx - 5, 1315, cx + 5, 1325], fill=(*secondary, 255))

    elif mode == "street":
        # Street Neon Pop (Magenta & Electric Lime)
        f_tag = _load_display_font(24, "black")
        tw = int(d.textlength(tmpl.header_label, font=f_tag)) + 64
        d.rounded_rectangle([cx - tw // 2, 138, cx + tw // 2, 188], radius=12, fill=(*accent, 255))
        d.text((cx, 163), tmpl.header_label, fill=(255, 255, 255, 255), font=f_tag, anchor="mm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=298, accent=secondary, highlight_fg=(10, 12, 16), font_style="black", font_size=70, max_chars_per_line=17
        )

    elif mode == "calm":
        # Calm Editorial Sage (Warm Ivory & Soft Sage Serif)
        f_kicker = _load_display_font(22, "serif")
        d.text((cx, 166), tmpl.header_label, fill=(*accent, 240), font=f_kicker, anchor="mm")
        d.line([(cx - 140, 202), (cx + 140, 202)], fill=(*secondary, 165), width=2)
        _draw_headline_with_highlight(
            canvas, main_text, y_start=304, accent=secondary, highlight_fg=(11, 20, 18), font_style="serif", font_size=64, max_chars_per_line=18
        )

    elif mode == "finance":
        # Wealth Emerald Grid (Business / Finance High-Trust)
        f_tag = _load_display_font(22, "mono")
        lbl = f"$  {tmpl.header_label}  •  {creator_raw[:14]}"
        tw = int(d.textlength(lbl, font=f_tag)) + 64
        d.rounded_rectangle([cx - tw // 2, 140, cx + tw // 2, 190], radius=10, fill=(8, 28, 20, 238), outline=(*accent, 235), width=2)
        d.text((cx, 165), lbl, fill=(*secondary, 255), font=f_tag, anchor="mm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=300, accent=accent, highlight_fg=(6, 18, 13), font_style="black", font_size=66, max_chars_per_line=18
        )

    elif mode == "impact_red":
        # Bold Impact Red (Sports / Debate / Hot Take)
        f_tag = _load_display_font(26, "condensed")
        tw = int(d.textlength(tmpl.header_label, font=f_tag)) + 76
        d.rectangle([cx - tw // 2, 136, cx + tw // 2, 190], fill=(*accent, 255))
        d.text((cx, 163), tmpl.header_label, fill=(255, 255, 255, 255), font=f_tag, anchor="mm")
        _draw_headline_with_highlight(
            canvas, main_text, y_start=302, accent=secondary, highlight_fg=(16, 6, 7), font_style="condensed", font_size=74, max_chars_per_line=17
        )

    else:
        # split_stack: OpusClip / Viral Streamer Split Pro (auto-clean if no facecam!)
        f_pill = _load_display_font(22, "black")
        live_txt = f"LIVE  •  {tag_text[:24]}"
        tw = int(d.textlength(live_txt, font=f_pill)) + 80
        px0, px1 = cx - tw // 2, cx + tw // 2
        pill_y = 148 if no_facecam else 44
        d.rounded_rectangle([px0, pill_y, px1, pill_y + 46], radius=23, fill=(14, 18, 28, 235), outline=(*accent, 230), width=2)
        d.ellipse([px0 + 20, pill_y + 16, px0 + 34, pill_y + 30], fill=(239, 68, 68, 255))
        d.text((cx + 10, pill_y + 23), live_txt, fill=(248, 250, 252, 255), font=f_pill, anchor="mm")

        _draw_headline_with_highlight(
            canvas, main_text, y_start=(286 if no_facecam else 152), accent=accent, highlight_fg=(10, 12, 16), font_style="black", font_size=(68 if no_facecam else 56), max_chars_per_line=(18 if no_facecam else 22)
        )
        if not no_facecam:
            _draw_luminous_seam(canvas, y=990, left_color=accent, right_color=(245, 158, 11), thickness=4)

    # Subtle bottom creator signature glass pill (clean translucent glass, zero heavy box)
    if mode != "cinematic":
        d = ImageDraw.Draw(canvas, "RGBA")
        sig = f"{handle_clean}  •  FOLLOW FOR MORE"
        f_sig = _load_display_font(21, "bold")
        sw = int(d.textlength(sig, font=f_sig)) + 52
        d.rounded_rectangle([cx - sw // 2, 1814, cx + sw // 2, 1858], radius=22, fill=(10, 14, 22, 175), outline=(255, 255, 255, 48), width=1)
        d.text((cx, 1836), sig, fill=(232, 238, 246, 225), font=f_sig, anchor="mm")

    dest = Path(out_png)
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, format="PNG")
    return dest
