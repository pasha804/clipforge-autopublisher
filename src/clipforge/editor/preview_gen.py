"""Generate studio-grade 9:16 visual previews for all 7 ClipForge templates using real overlays."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from .overlay_gen import (
    BUBBLE_SIZE,
    BUBBLE_X,
    BUBBLE_Y,
    _hex_to_rgb,
    _load_display_font,
    render_clip_overlay_png,
)
from .templates import ViralTemplate, list_templates


_DEMO_COPY: dict[str, dict] = {
    "podcast_studio": {
        "header_top": "PASHA_DEV · EP 142",
        "header_main": "THE $10M MINDSET SHIFT",
        "cap_l1": "YEH EK HABIT",
        "cap_l2_pre": "SAB",
        "cap_l2_hl": "BADAL DEGI",
        "caption_y": 1525,
        "scene_main": "podcast_scene.jpg",
    },
    "split_stack": {
        "header_top": "PRO STREAMER · VALORANT",
        "header_main": "WAIT FOR THIS 1V4 CLUTCH",
        "cap_l1": "NO WAY HE",
        "cap_l2_pre": "ACTUALLY",
        "cap_l2_hl": "HIT THAT!",
        "caption_y": 1545,
        "scene_top": "gamer_cam_scene.jpg",
        "scene_bot": "gameplay_scene.jpg",
    },
    "hook_card": {
        "header_top": "PASHA_DEV · VIRAL STORY",
        "header_main": "HE RISKED EVERYTHING IN 5 SECONDS",
        "cap_l1": "NOBODY EXPECTED",
        "cap_l2_pre": "THIS",
        "cap_l2_hl": "ENDING!",
        "caption_y": 1515,
        "scene_main": "hook_creator_scene.jpg",
    },
    "neon_bubble": {
        "header_top": "PRO PLAYS · HIGHLIGHT",
        "header_main": "SURVIVED ON 1 HP CLUTCH",
        "cap_l1": "BRO ACTUALLY",
        "cap_l2_pre": "SURVIVED",
        "cap_l2_hl": "ON 1 HP!",
        "caption_y": 1545,
        "scene_main": "gameplay_scene.jpg",
        "scene_cam": "gamer_cam_scene.jpg",
    },
    "breaking_news": {
        "header_top": "NEWSROOM · EXCLUSIVE",
        "header_main": "MAJOR AI UPDATE JUST DROPPED",
        "cap_l1": "EVERYONE NEEDS",
        "cap_l2_pre": "TO SEE",
        "cap_l2_hl": "THIS NOW",
        "caption_y": 1545,
        "scene_main": "news_scene.jpg",
    },
    "cinematic_noir": {
        "header_top": "PASHA FILMS · DOCU",
        "header_main": "THE UNTOLD STORY",
        "cap_l1": "SILENCE SPEAKS",
        "cap_l2_pre": "LOUDER THAN",
        "cap_l2_hl": "WORDS",
        "caption_y": 1525,
        "scene_main": "cinema_scene.jpg",
    },
    "cyber_gamer": {
        "header_top": "VCT PRO · ACE",
        "header_main": "UNREAL ZERO SECOND ACE",
        "cap_l1": "ONE TAP",
        "cap_l2_pre": "INSANE",
        "cap_l2_hl": "ACE!",
        "caption_y": 1545,
        "scene_top": "gamer_cam_scene.jpg",
        "scene_bot": "cyber_arena_scene.jpg",
    },
    "hormozi_kinetic": {
        "header_top": "PASHA_DEV · GROWTH",
        "header_main": "STOP WASTING YOUR 20S",
        "cap_l1": "THIS ONE SKILL",
        "cap_l2_pre": "PAYS",
        "cap_l2_hl": "FOREVER",
        "caption_y": 1535,
        "scene_main": "hormozi_scene.jpg",
    },
    "apple_minimal": {
        "header_top": "PASHA_DEV · TECH",
        "header_main": "HOW AI AGENTS ACTUALLY WORK",
        "cap_l1": "CLEAN CODE",
        "cap_l2_pre": "BUILT",
        "cap_l2_hl": "IN 60 SEC",
        "caption_y": 1535,
        "scene_main": "apple_minimal_scene.jpg",
    },
    "midnight_gold": {
        "header_top": "PASHA_DEV · MINDSET",
        "header_main": "DISCIPLINE BEATS TALENT",
        "cap_l1": "WORK IN SILENCE",
        "cap_l2_pre": "LET RESULTS",
        "cap_l2_hl": "SPEAK",
        "caption_y": 1535,
        "scene_main": "midnight_gold_scene.jpg",
    },
    "none": {
        "header_top": "",
        "header_main": "",
        "cap_l1": "PURE ORIGINAL",
        "cap_l2_pre": "CLEAN",
        "cap_l2_hl": "CAPTIONS",
        "caption_y": 1535,
        "scene_main": "hook_creator_scene.jpg",
    },
    "street_neon": {
        "header_top": "PASHA_DEV · VIRAL",
        "header_main": "NO WAY THIS ACTUALLY WORKED",
        "cap_l1": "STOP SCROLLING",
        "cap_l2_pre": "WATCH",
        "cap_l2_hl": "THIS NOW",
        "caption_y": 1535,
        "scene_main": "cyber_arena_scene.jpg",
    },
    "calm_editorial": {
        "header_top": "DAILY REFLECTION",
        "header_main": "PEACE BEGINS WITHIN",
        "cap_l1": "EK CHHOTI SI",
        "cap_l2_pre": "BAAT",
        "cap_l2_hl": "YAAD RAKHO",
        "caption_y": 1530,
        "scene_main": "cinema_scene.jpg",
    },
    "money_emerald": {
        "header_top": "FINANCE · SMART MONEY",
        "header_main": "HOW $100 TURNS INTO $10K",
        "cap_l1": "COMPOUNDING",
        "cap_l2_pre": "BEATS",
        "cap_l2_hl": "LUCK",
        "caption_y": 1535,
        "scene_main": "apple_minimal_scene.jpg",
    },
    "cinema_letterbox": {
        "header_top": "FILM CUT · 2.39:1",
        "header_main": "EVERY SECOND COUNTS",
        "cap_l1": "THE MOMENT",
        "cap_l2_pre": "CHANGES",
        "cap_l2_hl": "EVERYTHING",
        "caption_y": 1525,
        "scene_main": "cinema_scene.jpg",
    },
    "bold_impact_red": {
        "header_top": "HOT TAKE · LIVE",
        "header_main": "NOBODY IS READY FOR THIS",
        "cap_l1": "MOST PEOPLE",
        "cap_l2_pre": "MISS",
        "cap_l2_hl": "THIS!",
        "caption_y": 1535,
        "scene_main": "news_scene.jpg",
    },
}


def _find_demo_scene(filename: str) -> Path | None:
    """Locate bundled photorealistic demo scene plate across repo or frozen PyInstaller bundle."""
    candidates = [
        Path(__file__).resolve().parents[3] / "assets" / "demo_scenes" / filename,
        Path(__file__).resolve().parents[2] / "assets" / "demo_scenes" / filename,
        Path.cwd() / "assets" / "demo_scenes" / filename,
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def _cover_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Resize and center-crop image cleanly to fill target_w x target_h."""
    src_w, src_h = img.size
    scale = max(target_w / max(1, src_w), target_h / max(1, src_h))
    nw, nh = int(round(src_w * scale)), int(round(src_h * scale))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - target_w) // 2
    y0 = (nh - target_h) // 2
    return resized.crop((x0, y0, x0 + target_w, y0 + target_h))


def _fit_width(img: Image.Image, target_w: int) -> Image.Image:
    """Resize image preserving exact 16:9 aspect ratio at full width."""
    src_w, src_h = img.size
    new_h = max(2, int(round(src_h * (target_w / max(1, src_w)))))
    return img.resize((target_w, new_h), Image.Resampling.LANCZOS)


def _fallback_studio_plate(w: int, h: int, bg_rgb: tuple[int, int, int], accent: tuple[int, int, int]) -> Image.Image:
    """Graceful moody studio fallback when demo_scenes directory isn't present."""
    plate = Image.new("RGBA", (w, h), (*bg_rgb, 255))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([-w // 4, -h // 4, int(w * 0.85), int(h * 0.9)], fill=(*accent, 95))
    plate.alpha_composite(glow.filter(ImageFilter.GaussianBlur(90)))
    return plate


def _load_scene_or_fallback(filename: str, fallback_w: int, fallback_h: int, tmpl: ViralTemplate) -> Image.Image:
    p = _find_demo_scene(filename)
    if p is not None:
        try:
            return Image.open(p).convert("RGBA")
        except Exception:
            pass
    return _fallback_studio_plate(fallback_w, fallback_h, _hex_to_rgb(tmpl.bg_hex), _hex_to_rgb(tmpl.accent_hex))


def _make_blurred_ambient_bg(scene: Image.Image, width: int, height: int) -> Image.Image:
    """Match FFmpeg renderer's silky dark blurred 9:16 ambient backdrop."""
    bg = _cover_crop(scene, width // 4, height // 4)
    bg = bg.filter(ImageFilter.GaussianBlur(10))
    bg = bg.resize((width, height), Image.Resampling.BILINEAR)
    bg = ImageEnhance.Brightness(bg).enhance(0.62)
    bg = ImageEnhance.Color(bg).enhance(1.18)
    return bg.convert("RGBA")


def _draw_active_word_captions(
    canvas: Image.Image,
    y_center: int,
    line1: str,
    line2_prefix: str,
    line2_highlight: str,
    accent: tuple[int, int, int],
    font_style: str = "black",
) -> None:
    """Render realistic 1080x1920 active-word pop captions matching libass output."""
    d = ImageDraw.Draw(canvas, "RGBA")
    cx = canvas.width // 2
    f_main = _load_display_font(76, font_style)
    f_pop = _load_display_font(82, font_style)

    # Line 1 crisp bold white with thick outline + soft shadow (zero boxy rectangle)
    y1 = y_center - 54
    d.text((cx + 5, y1 + 6), line1, fill=(0, 0, 0, 215), font=f_main, anchor="mm")
    d.text(
        (cx, y1),
        line1,
        fill=(255, 255, 255, 255),
        font=f_main,
        anchor="mm",
        stroke_width=8,
        stroke_fill=(0, 0, 0, 255),
    )

    # Line 2: white prefix + glowing active-word color pop
    y2 = y_center + 48
    if line2_prefix:
        pw = int(d.textlength(line2_prefix + " ", font=f_main))
        hw = int(d.textlength(line2_highlight, font=f_pop))
        total_w = pw + hw
        x0 = cx - total_w // 2
        d.text((x0 + 5, y2 + 6), line2_prefix, fill=(0, 0, 0, 215), font=f_main, anchor="lm")
        d.text(
            (x0, y2),
            line2_prefix,
            fill=(255, 255, 255, 255),
            font=f_main,
            anchor="lm",
            stroke_width=8,
            stroke_fill=(0, 0, 0, 255),
        )
        hx = x0 + pw
        d.text((hx + 5, y2 + 6), line2_highlight, fill=(0, 0, 0, 225), font=f_pop, anchor="lm")
        d.text(
            (hx, y2),
            line2_highlight,
            fill=(*accent, 255),
            font=f_pop,
            anchor="lm",
            stroke_width=9,
            stroke_fill=(0, 0, 0, 255),
        )
    else:
        d.text((cx + 5, y2 + 6), line2_highlight, fill=(0, 0, 0, 225), font=f_pop, anchor="mm")
        d.text(
            (cx, y2),
            line2_highlight,
            fill=(*accent, 255),
            font=f_pop,
            anchor="mm",
            stroke_width=9,
            stroke_fill=(0, 0, 0, 255),
        )


def _draw_subtle_reels_rail(canvas: Image.Image) -> None:
    """Minimal translucent TikTok/Shorts engagement indicators on far-right edge for context."""
    d = ImageDraw.Draw(canvas, "RGBA")
    rx = canvas.width - 54
    f_tiny = _load_display_font(20, "bold")
    stats = [("heart", "148K"), ("comment", "2.6K"), ("share", "19K")]
    base_y = 1400
    for idx, (kind, label) in enumerate(stats):
        cy = base_y + idx * 106
        d.ellipse([rx - 28, cy - 28, rx + 28, cy + 28], fill=(0, 0, 0, 125), outline=(255, 255, 255, 70), width=2)
        if kind == "heart":
            d.ellipse([rx - 12, cy - 10, rx, cy + 2], fill=(244, 63, 94, 240))
            d.ellipse([rx, cy - 10, rx + 12, cy + 2], fill=(244, 63, 94, 240))
            d.polygon([(rx - 12, cy - 2), (rx + 12, cy - 2), (rx, cy + 13)], fill=(244, 63, 94, 240))
        elif kind == "comment":
            d.rounded_rectangle([rx - 12, cy - 10, rx + 12, cy + 7], radius=5, fill=(248, 250, 252, 235))
            d.polygon([(rx - 5, cy + 6), (rx + 2, cy + 6), (rx - 8, cy + 14)], fill=(248, 250, 252, 235))
        else:
            d.line([(rx - 11, cy), (rx + 9, cy)], fill=(248, 250, 252, 235), width=4)
            d.polygon([(rx + 2, cy - 9), (rx + 13, cy), (rx + 2, cy + 9)], fill=(248, 250, 252, 235))
        d.text((rx, cy + 44), label, fill=(241, 245, 249, 225), font=f_tiny, anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0, 190))


def generate_template_preview(
    tmpl: ViralTemplate,
    out_path: Path | str,
    width: int = 540,
    height: int = 960,
) -> Path:
    """Render an authentic 9:16 template preview by compositing real studio footage + real overlay_gen."""
    full_w, full_h = 1080, 1920
    copy = _DEMO_COPY.get(tmpl.id, _DEMO_COPY["podcast_studio"])
    mode = tmpl.layout_mode
    accent = _hex_to_rgb(tmpl.accent_hex)
    secondary = _hex_to_rgb(tmpl.secondary_hex)

    # 1. Build base video composition matching renderer.py geometry 1-to-1
    if mode in {"split", "cyber"}:
        top_src = _load_scene_or_fallback(copy["scene_top"], 1080, 740, tmpl)
        bot_src = _load_scene_or_fallback(copy["scene_bot"], 1080, 740, tmpl)
        canvas = _make_blurred_ambient_bg(bot_src, full_w, full_h)
        cam_crop = _cover_crop(top_src, 1080, 740)
        game_crop = _cover_crop(bot_src, 1080, 740)
        canvas.paste(cam_crop, (0, 250))
        canvas.paste(game_crop, (0, 990))
    elif mode == "bubble":
        main_src = _load_scene_or_fallback(copy["scene_main"], full_w, full_h, tmpl)
        cam_src = _load_scene_or_fallback(copy["scene_cam"], BUBBLE_SIZE, BUBBLE_SIZE, tmpl)
        canvas = _cover_crop(main_src, full_w, full_h).convert("RGBA")
        cam_sq = _cover_crop(cam_src, BUBBLE_SIZE, BUBBLE_SIZE).convert("RGBA")
        # Crisp antialiased circular mask matching renderer.py alphamerge
        ss = 4
        big_mask = Image.new("L", (BUBBLE_SIZE * ss, BUBBLE_SIZE * ss), 0)
        ImageDraw.Draw(big_mask).ellipse([ss, ss, BUBBLE_SIZE * ss - ss, BUBBLE_SIZE * ss - ss], fill=255)
        circle_mask = big_mask.resize((BUBBLE_SIZE, BUBBLE_SIZE), Image.Resampling.LANCZOS)
        canvas.paste(cam_sq, (BUBBLE_X, BUBBLE_Y), circle_mask)
    else:
        main_src = _load_scene_or_fallback(copy["scene_main"], 1080, 608, tmpl)
        canvas = _make_blurred_ambient_bg(main_src, full_w, full_h)
        main_16_9 = _fit_width(main_src, full_w)
        y_off = (full_h - main_16_9.height) // 2
        canvas.paste(main_16_9, (0, y_off))

    # 2. Composite our EXACT real overlay_gen.py studio overlay PNG
    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_ov = dest.with_suffix(".tmp_ov.png")
    try:
        render_clip_overlay_png(
            tmpl,
            header_top=copy["header_top"],
            header_main=copy["header_main"],
            out_png=tmp_ov,
            width=full_w,
            height=full_h,
        )
        overlay = Image.open(tmp_ov).convert("RGBA")
        canvas.alpha_composite(overlay)
    finally:
        tmp_ov.unlink(missing_ok=True)

    # 3. Composite active-word viral captions (exact style matching libass)
    hl_rgb = secondary if mode == "podcast" else accent
    if mode == "bubble":
        hl_rgb = (250, 204, 21)
    cap_style = "serif" if mode == "cinematic" else "black"
    _draw_active_word_captions(
        canvas,
        y_center=copy["caption_y"],
        line1=copy["cap_l1"],
        line2_prefix=copy["cap_l2_pre"],
        line2_highlight=copy["cap_l2_hl"],
        accent=hl_rgb,
        font_style=cap_style,
    )

    # 4. Subtle Reels/TikTok right rail + animated retention progress bar (at ~64%)
    if mode in {"split", "bubble", "cyber", "hook_card"}:
        _draw_subtle_reels_rail(canvas)
    d = ImageDraw.Draw(canvas, "RGBA")
    bar_rgb = secondary if mode == "podcast" else accent
    d.rectangle([0, full_h - 12, full_w, full_h], fill=(255, 255, 255, 30))
    d.rectangle([0, full_h - 12, int(full_w * 0.64), full_h], fill=(*bar_rgb, 245))

    # 5. Downscale cleanly with Lanczos anti-aliasing for sharp UI cards
    final = canvas.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    final.save(dest, format="PNG", optimize=True)
    return dest


def generate_all_previews(output_dir: Path | str) -> list[Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for tmpl in list_templates():
        paths.append(generate_template_preview(tmpl, out / f"{tmpl.id}.png"))
    return paths
