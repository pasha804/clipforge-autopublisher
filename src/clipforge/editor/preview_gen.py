"""Generate high-impact, creator-grade 9:16 visual previews for all 7 ClipForge templates."""

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .templates import ViralTemplate, list_templates


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _load_font(size: int, style: str = "black"):
    font_map = {
        "black": [r"C:\Windows\Fonts\seguibl.ttf", r"C:\Windows\Fonts\impact.ttf", r"C:\Windows\Fonts\arialbd.ttf"],
        "bold": [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\bahnschrift.ttf"],
        "condensed": [r"C:\Windows\Fonts\impact.ttf", r"C:\Windows\Fonts\bahnschrift.ttf", r"C:\Windows\Fonts\arialbd.ttf"],
        "serif": [r"C:\Windows\Fonts\georgiab.ttf", r"C:\Windows\Fonts\georgia.ttf", r"C:\Windows\Fonts\arialbd.ttf"],
        "mono": [r"C:\Windows\Fonts\consolab.ttf", r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\arialbd.ttf"],
        "regular": [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"],
    }
    for path in font_map.get(style, font_map["bold"]):
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _vertical_gradient(w: int, h: int, top_rgb: tuple[int, int, int], bot_rgb: tuple[int, int, int]) -> Image.Image:
    base = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(base)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t)
        g = int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t)
        b = int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b, 255))
    return base


def _add_glow(canvas: Image.Image, bbox: list[int], color: tuple[int, int, int], alpha: int = 120, radius: int = 28) -> None:
    glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse(bbox, fill=(*color, alpha))
    glow = glow.filter(ImageFilter.GaussianBlur(radius))
    canvas.alpha_composite(glow)


def _draw_rounded_glow_border(
    canvas: Image.Image,
    bbox: list[int],
    color: tuple[int, int, int],
    radius: int = 18,
    width: int = 4,
    blur: int = 12,
) -> None:
    """Apply a subtle translucent edge glow instead of harsh boxy borders."""
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.rounded_rectangle(bbox, radius=radius, outline=(*color, 75), width=max(1, width // 2))
    layer = layer.filter(ImageFilter.GaussianBlur(max(6, blur)))
    canvas.alpha_composite(layer)
    d = ImageDraw.Draw(canvas, "RGBA")
    d.rounded_rectangle(bbox, radius=radius, outline=(255, 255, 255, 38), width=1)


def _draw_person_silhouette(
    canvas: Image.Image,
    cx: int,
    cy: int,
    scale: float,
    rim_left: tuple[int, int, int],
    rim_right: tuple[int, int, int],
    with_headset: bool = False,
    with_mic: bool = False,
) -> None:
    """Draw a stylized lit creator portrait silhouette (no flat wireframe circles)."""
    _add_glow(canvas, [int(cx - 110 * scale), int(cy - 90 * scale), int(cx + 30 * scale), int(cy + 60 * scale)], rim_left, alpha=95, radius=32)
    _add_glow(canvas, [int(cx - 20 * scale), int(cy - 85 * scale), int(cx + 120 * scale), int(cy + 65 * scale)], rim_right, alpha=95, radius=32)

    d = ImageDraw.Draw(canvas)
    # Shoulders / torso
    sh_w = int(86 * scale)
    sh_h = int(78 * scale)
    d.pieslice(
        [cx - sh_w, cy + int(16 * scale), cx + sh_w, cy + int(16 * scale) + sh_h * 2],
        180,
        360,
        fill=(18, 22, 32, 255),
        outline=(*rim_left, 160),
        width=2,
    )
    # Neck
    d.rectangle([cx - int(14 * scale), cy + int(4 * scale), cx + int(14 * scale), cy + int(28 * scale)], fill=(28, 30, 42, 255))
    # Head
    hr = int(36 * scale)
    d.ellipse([cx - hr, cy - int(48 * scale), cx + hr, cy + int(16 * scale)], fill=(24, 28, 38, 255), outline=(*rim_right, 200), width=2)
    # Rim light arc on cheek/jaw
    d.arc([cx - hr + 2, cy - int(46 * scale), cx + hr - 2, cy + int(14 * scale)], 290, 65, fill=(*rim_right, 230), width=3)
    d.arc([cx - hr + 2, cy - int(46 * scale), cx + hr - 2, cy + int(14 * scale)], 125, 245, fill=(*rim_left, 200), width=2)

    if with_headset:
        # Band
        d.arc([cx - hr - 7, cy - int(55 * scale), cx + hr + 7, cy + int(12 * scale)], 190, 350, fill=(45, 52, 68, 255), width=max(4, int(6 * scale)))
        # Earcups with glowing LED rings
        d.rounded_rectangle([cx - hr - 11, cy - int(26 * scale), cx - hr + 3, cy + int(2 * scale)], radius=5, fill=(28, 34, 46, 255), outline=(*rim_left, 255), width=2)
        d.rounded_rectangle([cx + hr - 3, cy - int(26 * scale), cx + hr + 11, cy + int(2 * scale)], radius=5, fill=(28, 34, 46, 255), outline=(*rim_right, 255), width=2)

    if with_mic:
        # Studio boom arm + condenser microphone
        mx = cx + int(44 * scale)
        my = cy + int(22 * scale)
        d.line([(mx + int(55 * scale), my + int(45 * scale)), (mx + 6, my + 8)], fill=(65, 74, 88, 255), width=5)
        d.rounded_rectangle([mx - 9, my - 16, mx + 9, my + 12], radius=8, fill=(38, 44, 54, 255), outline=(*rim_right, 230), width=2)
        d.line([(mx - 5, my - 6), (mx + 5, my - 6)], fill=(*rim_right, 180), width=2)
        d.line([(mx - 5, my), (mx + 5, my)], fill=(*rim_right, 180), width=2)


def _draw_action_scene(
    canvas: Image.Image,
    bbox: list[int],
    primary: tuple[int, int, int],
    secondary: tuple[int, int, int],
    mode: str = "fps",
) -> None:
    """Draw a high-energy stylized gameplay/action backdrop inside bbox."""
    x0, y0, x1, y1 = bbox
    w, h = x1 - x0, y1 - y0
    scene = _vertical_gradient(w, h, (12, 18, 34), (24, 14, 32) if mode == "cyber" else (10, 26, 36))
    sd = ImageDraw.Draw(scene)

    horizon = int(h * 0.48)
    # Atmospheric horizon flare
    _add_glow(scene, [int(w * 0.15), horizon - 55, int(w * 0.85), horizon + 55], primary, alpha=110, radius=36)
    _add_glow(scene, [int(w * 0.55), horizon - 35, int(w * 0.95), horizon + 45], secondary, alpha=85, radius=30)

    # Perspective arena grid lines
    cx = w // 2
    for i in range(-6, 7):
        sd.line([(cx + i * 16, horizon), (cx + i * 85, h)], fill=(*primary, 75), width=2)
    for row in range(1, 7):
        yy = horizon + int((row / 6) ** 1.65 * (h - horizon))
        sd.line([(0, yy), (w, yy)], fill=(*primary, 65), width=1)

    # Stylized buildings / skyline silhouettes above horizon
    heights = [38, 62, 45, 78, 52, 34, 68, 48, 58, 36]
    bw = max(24, w // len(heights))
    for idx, bh in enumerate(heights):
        bx0 = idx * bw
        sd.rectangle([bx0, horizon - bh, bx0 + bw - 3, horizon], fill=(10, 14, 24, 240))
        if idx % 2 == 0:
            sd.rectangle([bx0 + 6, horizon - bh + 10, bx0 + 12, horizon - bh + 18], fill=(*secondary, 175))

    # Tactical crosshair / reticle
    rx, ry = int(w * 0.52), int(h * 0.44)
    sd.ellipse([rx - 28, ry - 28, rx + 28, ry + 28], outline=(*secondary, 220), width=2)
    sd.line([(rx - 40, ry), (rx - 14, ry)], fill=(*secondary, 240), width=2)
    sd.line([(rx + 14, ry), (rx + 40, ry)], fill=(*secondary, 240), width=2)
    sd.line([(rx, ry - 40), (rx, ry - 14)], fill=(*secondary, 240), width=2)
    sd.line([(rx, ry + 14), (rx, ry + 40)], fill=(*secondary, 240), width=2)
    sd.ellipse([rx - 4, ry - 4, rx + 4, ry + 4], fill=(255, 70, 70, 255))

    # Micro HUD bars cleanly placed along bottom-left (away from top headers & split captions)
    f_hud = _load_font(12, "mono")
    hud_y = h - 34
    sd.rounded_rectangle([12, hud_y, 124, hud_y + 22], radius=5, fill=(0, 0, 0, 175), outline=(*primary, 190), width=1)
    sd.text((20, hud_y + 11), "HP 100 | ACE", fill=(235, 245, 255, 240), font=f_hud, anchor="lm")
    if mode == "cyber":
        sd.rounded_rectangle([134, hud_y, 254, hud_y + 22], radius=5, fill=(0, 0, 0, 185), outline=(*secondary, 210), width=1)
        sd.text((194, hud_y + 11), "+100 HEADSHOT", fill=(*secondary, 255), font=f_hud, anchor="mm")

    # Rounded mask paste
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, w, h], radius=16, fill=255)
    canvas.paste(scene, (x0, y0), mask)


def _draw_viral_captions(
    canvas: Image.Image,
    y_center: int,
    line1_white: str,
    line2_prefix: str,
    line2_highlight: str,
    highlight_bg: tuple[int, int, int],
    highlight_fg: tuple[int, int, int] = (10, 12, 18),
    font_style: str = "black",
    size: int = 34,
) -> None:
    """Render bold Hormozi/MrBeast pop captions with heavy black outline + active word color pill."""
    w = canvas.width
    d = ImageDraw.Draw(canvas)
    font = _load_font(size, font_style)

    # Line 1 with thick stroke + drop shadow
    y1 = y_center - int(size * 0.68)
    d.text((w // 2 + 3, y1 + 4), line1_white, fill=(0, 0, 0, 230), font=font, anchor="mm")
    d.text(
        (w // 2, y1),
        line1_white,
        fill=(255, 255, 255, 255),
        font=font,
        anchor="mm",
        stroke_width=4,
        stroke_fill=(0, 0, 0, 255),
    )

    # Line 2: optional white prefix + active highlighted pill
    y2 = y_center + int(size * 0.58)
    if line2_prefix:
        full_w = int(d.textlength(line2_prefix + " ", font=font))
        hl_w = int(d.textlength(line2_highlight, font=font))
        total_w = full_w + hl_w + 22
        start_x = (w - total_w) // 2
        d.text(
            (start_x, y2),
            line2_prefix,
            fill=(255, 255, 255, 255),
            font=font,
            anchor="lm",
            stroke_width=4,
            stroke_fill=(0, 0, 0, 255),
        )
        px0 = start_x + full_w - 4
        px1 = px0 + hl_w + 22
        d.rounded_rectangle([px0, y2 - int(size * 0.62), px1, y2 + int(size * 0.60)], radius=10, fill=(*highlight_bg, 255))
        d.text(((px0 + px1) // 2, y2), line2_highlight, fill=(*highlight_fg, 255), font=font, anchor="mm")
    else:
        hl_w = int(d.textlength(line2_highlight, font=font))
        px0 = (w - hl_w) // 2 - 16
        px1 = (w + hl_w) // 2 + 16
        d.rounded_rectangle([px0, y2 - int(size * 0.62), px1, y2 + int(size * 0.60)], radius=10, fill=(*highlight_bg, 255))
        d.text((w // 2, y2), line2_highlight, fill=(*highlight_fg, 255), font=font, anchor="mm")


def _draw_social_rail(canvas: Image.Image) -> None:
    """Subtle right-edge Reels/TikTok vector reaction icons (zero broken emoji boxes)."""
    d = ImageDraw.Draw(canvas, "RGBA")
    rx = canvas.width - 30
    f_tiny = _load_font(11, "bold")
    stats = [("heart", "142K"), ("comment", "2.4K"), ("share", "18K")]
    base_y = canvas.height - 235
    for idx, (kind, label) in enumerate(stats):
        cy = base_y + idx * 56
        d.ellipse([rx - 15, cy - 15, rx + 15, cy + 15], fill=(0, 0, 0, 150), outline=(255, 255, 255, 90), width=1)
        if kind == "heart":
            d.ellipse([rx - 7, cy - 5, rx, cy + 2], fill=(244, 63, 94, 245))
            d.ellipse([rx, cy - 5, rx + 7, cy + 2], fill=(244, 63, 94, 245))
            d.polygon([(rx - 7, cy), (rx + 7, cy), (rx, cy + 8)], fill=(244, 63, 94, 245))
        elif kind == "comment":
            d.rounded_rectangle([rx - 7, cy - 6, rx + 7, cy + 4], radius=3, fill=(248, 250, 252, 235))
            d.polygon([(rx - 3, cy + 4), (rx + 1, cy + 4), (rx - 4, cy + 8)], fill=(248, 250, 252, 235))
        else:
            # Share forward arrow
            d.polygon([(rx + 1, cy - 7), (rx + 8, cy), (rx + 1, cy + 7)], fill=(248, 250, 252, 235))
            d.rectangle([rx - 7, cy - 2, rx + 2, cy + 2], fill=(248, 250, 252, 235))
        d.text((rx, cy + 23), label, fill=(225, 232, 240, 225), font=f_tiny, anchor="mm")


def render_template_preview(tmpl: ViralTemplate, out_file: Path, width: int = 450, height: int = 800) -> Path:
    """Render a crisp, high-impact 9:16 viral mockup card matching each template's real art direction."""
    bg = _hex_to_rgb(tmpl.bg_hex)
    accent = _hex_to_rgb(tmpl.accent_hex)
    secondary = _hex_to_rgb(tmpl.secondary_hex)

    # Rich dark gradient canvas
    bot_bg = tuple(max(0, min(255, c + 12)) for c in bg)
    canvas = _vertical_gradient(width, height, bg, bot_bg)
    d = ImageDraw.Draw(canvas)

    f_pill = _load_font(14, "bold")
    f_head = _load_font(26, "black")
    f_serif = _load_font(24, "serif")
    f_mono = _load_font(13, "mono")
    f_sub_sm = _load_font(14, "bold")

    if tmpl.layout_mode == "split":
        # SPLIT STACK PRO: Warm streamer facecam top + FPS arena bottom + Hormozi yellow pop captions
        _add_glow(canvas, [-40, -40, width + 40, 320], accent, alpha=55, radius=55)
        # Top Facecam card
        cam_box = [24, 96, width - 24, 372]
        cam_bg = _vertical_gradient(cam_box[2] - cam_box[0], cam_box[3] - cam_box[1], (28, 22, 42), (14, 18, 28))
        mask_c = Image.new("L", cam_bg.size, 0)
        ImageDraw.Draw(mask_c).rounded_rectangle([0, 0, cam_bg.width, cam_bg.height], radius=18, fill=255)
        canvas.paste(cam_bg, (cam_box[0], cam_box[1]), mask_c)
        _draw_person_silhouette(canvas, width // 2, 248, 1.35, accent, (56, 189, 248), with_headset=True, with_mic=True)
        _draw_rounded_glow_border(canvas, cam_box, accent, radius=18, width=3, blur=10)

        # Live pill inside top-left
        d.rounded_rectangle([40, 112, 152, 138], radius=13, fill=(220, 38, 38, 245))
        d.ellipse([50, 120, 60, 130], fill=(255, 255, 255, 255))
        d.text((104, 125), "LIVE  48.2K", fill=(255, 255, 255, 255), font=_load_font(12, "bold"), anchor="mm")

        # Bottom gameplay arena
        game_box = [24, 392, width - 24, 738]
        _draw_action_scene(canvas, game_box, accent, (56, 189, 248), mode="fps")
        _draw_rounded_glow_border(canvas, game_box, (250, 204, 21), radius=18, width=2, blur=8)

        # Top punchy header pill
        d.rounded_rectangle([24, 24, width - 24, 80], radius=14, fill=(14, 18, 28, 235), outline=(*accent, 220), width=2)
        d.text((width // 2, 52), "WAIT FOR THIS 1v4 CLUTCH!", fill=accent, font=_load_font(23, "black"), anchor="mm")

        _draw_viral_captions(canvas, 405, "NO WAY HE", "ACTUALLY", "HIT THAT!", accent, (10, 12, 16), size=34)
        _draw_social_rail(canvas)

    elif tmpl.layout_mode == "card":
        # VIRAL HOOK CARD: High-contrast white/crimson story hook card + moody center video + crimson pop captions
        _add_glow(canvas, [40, 180, width - 40, 650], accent, alpha=70, radius=60)
        # Main video frame
        vid_box = [22, 178, width - 22, 742]
        vid_bg = _vertical_gradient(vid_box[2] - vid_box[0], vid_box[3] - vid_box[1], (38, 12, 18), (12, 14, 22))
        mask_v = Image.new("L", vid_bg.size, 0)
        ImageDraw.Draw(mask_v).rounded_rectangle([0, 0, vid_bg.width, vid_bg.height], radius=20, fill=255)
        canvas.paste(vid_bg, (vid_box[0], vid_box[1]), mask_v)
        _draw_person_silhouette(canvas, width // 2, 415, 1.55, accent, (248, 250, 252), with_mic=True)
        _draw_rounded_glow_border(canvas, vid_box, accent, radius=20, width=3, blur=12)

        # Top Viral Story Card (clean high-contrast white/dark editorial hook card)
        d.rounded_rectangle([22, 24, width - 22, 160], radius=18, fill=(248, 250, 252, 255))
        d.rounded_rectangle([38, 38, 146, 62], radius=6, fill=(*accent, 255))
        d.text((92, 50), "WAIT FOR IT", fill=(255, 255, 255, 255), font=_load_font(12, "black"), anchor="mm")
        d.text((width - 38, 50), "@CLIPFORGE", fill=(100, 116, 139, 255), font=_load_font(12, "bold"), anchor="rm")
        d.text((38, 92), "HE RISKED EVERYTHING", fill=(15, 23, 42, 255), font=_load_font(26, "black"), anchor="lm")
        d.text((38, 126), "IN THE FINAL 5 SECONDS...", fill=(*accent, 255), font=_load_font(22, "black"), anchor="lm")

        _draw_viral_captions(canvas, 610, "NOBODY EXPECTED", "THIS", "ENDING", accent, (255, 255, 255), size=34)
        _draw_social_rail(canvas)

    elif tmpl.layout_mode == "bubble":
        # NEON FACE BUBBLE: Full-bleed vertical gameplay + glowing neon corner facecam bubble
        full_box = [16, 18, width - 16, 756]
        _draw_action_scene(canvas, full_box, accent, (245, 158, 11), mode="fps")
        _draw_rounded_glow_border(canvas, full_box, accent, radius=22, width=3, blur=10)

        # Top sleek highlight badge
        d.rounded_rectangle([34, 36, width - 34, 88], radius=14, fill=(8, 14, 26, 215), outline=(*accent, 210), width=2)
        d.text((width // 2, 62), "FULL-SCREEN INSANE PLAY", fill=(255, 255, 255, 255), font=_load_font(22, "black"), anchor="mm")

        # Floating Neon Face Bubble (bottom-right)
        bcx, bcy, br = width - 102, 475, 72
        _add_glow(canvas, [bcx - br - 18, bcy - br - 18, bcx + br + 18, bcy + br + 18], accent, alpha=145, radius=24)
        bubble_img = _vertical_gradient(br * 2, br * 2, (22, 34, 58), (12, 18, 30))
        _draw_person_silhouette(bubble_img, br, br + 16, 0.92, accent, (250, 204, 21), with_headset=True)
        bmask = Image.new("L", (br * 2, br * 2), 0)
        ImageDraw.Draw(bmask).ellipse([0, 0, br * 2, br * 2], fill=255)
        canvas.paste(bubble_img, (bcx - br, bcy - br), bmask)
        d.ellipse([bcx - br, bcy - br, bcx + br, bcy + br], outline=(*accent, 255), width=5)
        d.ellipse([bcx - br - 5, bcy - br - 5, bcx + br + 5, bcy + br + 5], outline=(250, 204, 21, 180), width=2)

        _draw_viral_captions(canvas, 625, "BRO ACTUALLY", "SURVIVED", "ON 1 HP!", (250, 204, 21), (10, 12, 16), size=34)
        _draw_social_rail(canvas)

    elif tmpl.layout_mode == "podcast":
        # PODCAST STUDIO GOLD: Executive emerald & champagne gold studio with acoustic wall + bokeh + waveform
        _add_glow(canvas, [-30, 60, 240, 340], accent, alpha=85, radius=65)
        _add_glow(canvas, [220, 200, width + 40, 520], secondary, alpha=85, radius=65)

        # Studio framed portrait
        stud_box = [24, 108, width - 24, 575]
        s_w, s_h = stud_box[2] - stud_box[0], stud_box[3] - stud_box[1]
        s_img = _vertical_gradient(s_w, s_h, (12, 34, 30), (10, 16, 20))
        sd = ImageDraw.Draw(s_img)
        # Acoustic vertical wood/studio slats
        for sx in range(12, s_w, 22):
            sd.rectangle([sx, 0, sx + 8, s_h], fill=(22, 30, 34, 95))
        # Warm tungsten studio bokeh circles
        for bx, by, br_b, col in [(62, 85, 22, secondary), (335, 95, 28, accent), (310, 210, 16, secondary), (80, 250, 18, accent)]:
            _add_glow(s_img, [bx - br_b, by - br_b, bx + br_b, by + br_b], col, alpha=110, radius=14)
        _draw_person_silhouette(s_img, s_w // 2 - 14, int(s_h * 0.50), 1.55, accent, secondary, with_headset=False, with_mic=True)

        # Audio waveform spectrum at bottom of studio frame
        wave_y = s_h - 46
        for i, wx in enumerate(range(36, s_w - 36, 12)):
            amp = int(12 + abs(math.sin(i * 0.55) * 26) + (i % 3) * 4)
            bar_col = secondary if (i % 4 == 0) else accent
            sd.rounded_rectangle([wx, wave_y - amp, wx + 6, wave_y + amp], radius=3, fill=(*bar_col, 235))

        smask = Image.new("L", (s_w, s_h), 0)
        ImageDraw.Draw(smask).rounded_rectangle([0, 0, s_w, s_h], radius=20, fill=255)
        canvas.paste(s_img, (stud_box[0], stud_box[1]), smask)
        _draw_rounded_glow_border(canvas, stud_box, secondary, radius=20, width=3, blur=10)

        # Top luxury podcast header
        d.rounded_rectangle([104, 22, width - 104, 50], radius=14, fill=(10, 44, 36, 255), outline=(*accent, 235), width=2)
        d.text((width // 2, 36), "EXECUTIVE PODCAST · EP. 142", fill=(236, 253, 245, 255), font=_load_font(12, "bold"), anchor="mm")
        d.text((width // 2, 76), "THE $10M MINDSET SHIFT", fill=(248, 250, 252, 255), font=_load_font(25, "black"), anchor="mm")

        _draw_viral_captions(canvas, 650, "THIS ONE HABIT", "CHANGED", "EVERYTHING", secondary, (12, 16, 20), size=33)

    elif tmpl.layout_mode == "news":
        # BREAKING NEWS ALERT: Stark broadcast red chyron + live newsroom frame + lower-third ticker
        _add_glow(canvas, [40, 120, width - 40, 480], accent, alpha=70, radius=60)

        # Top broadcast bar
        d.rectangle([0, 0, width, 118], fill=(16, 16, 20, 255))
        d.rectangle([0, 0, width, 6], fill=(*accent, 255))
        d.rounded_rectangle([18, 20, 174, 48], radius=4, fill=(*accent, 255))
        d.ellipse([28, 29, 38, 39], fill=(255, 255, 255, 255))
        d.text((104, 34), "LIVE · BREAKING", fill=(255, 255, 255, 255), font=_load_font(12, "black"), anchor="mm")
        d.text((width - 22, 34), "21:44 LOCAL", fill=(203, 213, 225, 255), font=f_mono, anchor="rm")
        d.text((width // 2, 84), "MAJOR UPDATE JUST DROPPED", fill=(255, 255, 255, 255), font=_load_font(25, "condensed"), anchor="mm")

        # Main broadcast frame
        n_box = [18, 128, width - 18, 534]
        n_w, n_h = n_box[2] - n_box[0], n_box[3] - n_box[1]
        n_img = _vertical_gradient(n_w, n_h, (26, 28, 38), (12, 12, 16))
        _draw_person_silhouette(n_img, n_w // 2, int(n_h * 0.56), 1.5, accent, (255, 255, 255), with_mic=True)
        # Camera viewfinder ticks
        nd = ImageDraw.Draw(n_img)
        for cx_t, cy_t, dx, dy in [(14, 14, 18, 18), (n_w - 14, 14, -18, 18), (14, n_h - 14, 18, -18), (n_w - 14, n_h - 14, -18, -18)]:
            nd.line([(cx_t, cy_t), (cx_t + dx, cy_t)], fill=(255, 255, 255, 160), width=2)
            nd.line([(cx_t, cy_t), (cx_t, cy_t + dy)], fill=(255, 255, 255, 160), width=2)
        canvas.paste(n_img, (n_box[0], n_box[1]))
        d.rectangle(n_box, outline=(*accent, 235), width=3)

        # Lower-third News Ticker Strip
        d.rectangle([0, 548, width, 586], fill=(*accent, 255))
        d.rectangle([0, 548, 108, 586], fill=(255, 255, 255, 255))
        d.text((54, 567), "ALERT", fill=(*accent, 255), font=_load_font(16, "black"), anchor="mm")
        d.text((120, 567), "VIRAL STORY TRENDING NOW • FULL DETAILS", fill=(255, 255, 255, 255), font=_load_font(13, "bold"), anchor="lm")

        _draw_viral_captions(canvas, 668, "EVERYONE NEEDS", "TO SEE", "THIS NOW", accent, (255, 255, 255), size=34)

    elif tmpl.layout_mode == "cinematic":
        # CINEMATIC DARK LUXURY: Obsidian film grain feel, brushed gold hairlines, 2.39:1 widescreen letterbox
        _add_glow(canvas, [60, 210, width - 60, 520], accent, alpha=75, radius=70)

        # Top cinema header (editorial serif)
        d.text((width // 2, 54), "C I N E M A   C U T", fill=(*accent, 230), font=_load_font(13, "bold"), anchor="mm")
        d.line([(96, 74), (width - 96, 74)], fill=(*accent, 140), width=1)
        d.text((width // 2, 106), "THE UNTOLD STORY", fill=(248, 250, 252, 255), font=f_serif, anchor="mm")

        # Widescreen letterboxed cinema frame
        c_box = [18, 210, width - 18, 505]
        c_w, c_h = c_box[2] - c_box[0], c_box[3] - c_box[1]
        c_img = _vertical_gradient(c_w, c_h, (28, 22, 16), (10, 10, 14))
        _add_glow(c_img, [int(c_w * 0.2), int(c_h * 0.15), int(c_w * 0.8), int(c_h * 0.85)], accent, alpha=110, radius=48)
        cd = ImageDraw.Draw(c_img)
        # Golden hour horizon + dramatic silhouette
        cd.rectangle([0, int(c_h * 0.68), c_w, c_h], fill=(8, 8, 12, 255))
        _draw_person_silhouette(c_img, c_w // 2, int(c_h * 0.58), 1.15, accent, (255, 240, 200))
        # Micro cinema camera markers
        cd.text((16, 16), "● REC  4K 24FPS", fill=(*accent, 210), font=_load_font(11, "mono"), anchor="lm")
        cd.text((c_w - 16, 16), "ISO 800  F/1.4", fill=(220, 220, 230, 180), font=_load_font(11, "mono"), anchor="rm")
        canvas.paste(c_img, (c_box[0], c_box[1]))
        _draw_rounded_glow_border(canvas, c_box, accent, radius=4, width=2, blur=10)

        # Refined luxury captions
        _draw_viral_captions(canvas, 618, "SILENCE SPEAKS", "LOUDER THAN", "WORDS", accent, (10, 10, 12), font_style="serif", size=29)

    else:
        # CYBER GAMER HUD: Dual neon cyan & hot magenta esports frame with tactical HUD brackets
        _add_glow(canvas, [-40, 60, 220, 340], accent, alpha=80, radius=55)
        _add_glow(canvas, [220, 380, width + 40, 720], secondary, alpha=85, radius=55)

        # Top telemetry bar
        d.rounded_rectangle([20, 20, width - 20, 78], radius=10, fill=(8, 14, 28, 235), outline=(*accent, 230), width=2)
        d.text((36, 38), "PRO PLAY // 240FPS", fill=secondary, font=_load_font(12, "mono"), anchor="lm")
        d.text((width - 36, 38), "HUD v2", fill=accent, font=_load_font(12, "mono"), anchor="rm")
        d.text((width // 2, 60), "UNREAL ZERO-SECOND ACE", fill=(255, 255, 255, 255), font=_load_font(21, "black"), anchor="mm")

        # Top cyan-rimmed facecam
        cam_box = [48, 96, width - 48, 340]
        c_w, c_h = cam_box[2] - cam_box[0], cam_box[3] - cam_box[1]
        c_img = _vertical_gradient(c_w, c_h, (12, 24, 46), (22, 10, 34))
        _draw_person_silhouette(c_img, c_w // 2, int(c_h * 0.56), 1.25, accent, secondary, with_headset=True, with_mic=True)
        mask_cy = Image.new("L", (c_w, c_h), 0)
        ImageDraw.Draw(mask_cy).rounded_rectangle([0, 0, c_w, c_h], radius=16, fill=255)
        canvas.paste(c_img, (cam_box[0], cam_box[1]), mask_cy)
        _draw_rounded_glow_border(canvas, cam_box, accent, radius=16, width=3, blur=12)

        # Bottom magenta-rimmed esports arena
        g_box = [20, 362, width - 20, 738]
        _draw_action_scene(canvas, g_box, accent, secondary, mode="cyber")
        _draw_rounded_glow_border(canvas, g_box, secondary, radius=16, width=3, blur=12)

        _draw_viral_captions(canvas, 376, "ONE TAP", "INSANE", "ACE!", accent, (6, 10, 20), size=34)
        _draw_social_rail(canvas)

    # Clean bottom brand pill (auto-sized with generous padding)
    f_foot = _load_font(11, "bold")
    foot_label = f"{tmpl.name.upper()}  •  9:16 AUTO-CAPTIONS"
    fw = int(d.textlength(foot_label, font=f_foot))
    px0 = max(18, (width - fw) // 2 - 20)
    px1 = min(width - 18, (width + fw) // 2 + 20)
    d.rounded_rectangle([px0, height - 42, px1, height - 14], radius=14, fill=(8, 12, 20, 230), outline=(*accent, 140), width=1)
    d.text((width // 2, height - 28), foot_label, fill=(220, 230, 242, 240), font=f_foot, anchor="mm")

    out_file.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_file, format="PNG", optimize=True)
    return out_file


def generate_all_previews(out_dir: Path | str) -> list[Path]:
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    generated = []
    for tmpl in list_templates():
        generated.append(render_template_preview(tmpl, dest / f"{tmpl.id}.png"))
    return generated
