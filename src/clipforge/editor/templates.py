"""7 Viral 9:16 Video Templates (3 Classic + 4 Custom Viral Designs)."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ViralTemplate:
    id: str
    name: str
    tagline: str
    badge: str
    layout_mode: str
    bg_hex: str
    accent_hex: str
    secondary_hex: str
    subtitle_color: str
    subtitle_bg: str
    header_label: str
    description: str

    def to_dict(self) -> dict:
        return asdict(self)


TEMPLATES: dict[str, ViralTemplate] = {
    "split_stack": ViralTemplate(
        id="split_stack",
        name="Split Stack Pro",
        tagline="Facecam Top + Gameplay Bottom",
        badge="CLASSIC",
        layout_mode="split",
        bg_hex="#0F172A",
        accent_hex="#FACC15",
        secondary_hex="#FFFFFF",
        subtitle_color="yellow",
        subtitle_bg="black@0.85",
        header_label="LIVE REACTION",
        description="High-retention reaction layout framing the speaker above full gameplay with bold electric yellow borders.",
    ),
    "hook_card": ViralTemplate(
        id="hook_card",
        name="Viral Hook Card",
        tagline="Bold Story Header + Full Gameplay",
        badge="CLASSIC",
        layout_mode="card",
        bg_hex="#090D16",
        accent_hex="#EF4444",
        secondary_hex="#F8FAFC",
        subtitle_color="white",
        subtitle_bg="black@0.88",
        header_label="WAIT FOR IT",
        description="Top dark story card with crimson emphasis words and large center gameplay optimized for 4:5 Reels & Shorts.",
    ),
    "neon_bubble": ViralTemplate(
        id="neon_bubble",
        name="Neon Face Bubble",
        tagline="Full-Screen Action + Corner Cam",
        badge="CLASSIC",
        layout_mode="bubble",
        bg_hex="#0B1020",
        accent_hex="#22D3EE",
        secondary_hex="#A855F7",
        subtitle_color="yellow",
        subtitle_bg="black@0.75",
        header_label="HIGHLIGHT",
        description="Full vertical gameplay with floating streamer cam overlay and high-contrast pop captions.",
    ),
    "podcast_studio": ViralTemplate(
        id="podcast_studio",
        name="Podcast Studio Gold",
        tagline="Emerald & Champagne Executive",
        badge="NEW",
        layout_mode="podcast",
        bg_hex="#0B1114",
        accent_hex="#10B981",
        secondary_hex="#FBBF24",
        subtitle_color="#FBBF24",
        subtitle_bg="0x0B1114@0.88",
        header_label="PODCAST CLIP",
        description="Executive emerald-and-gold studio aesthetic crafted for podcasts, interviews, and talking-head insights.",
    ),
    "breaking_news": ViralTemplate(
        id="breaking_news",
        name="Breaking News Alert",
        tagline="Urgency Crimson + Live Ticker",
        badge="NEW",
        layout_mode="news",
        bg_hex="#09090B",
        accent_hex="#DC2626",
        secondary_hex="#FFFFFF",
        subtitle_color="white",
        subtitle_bg="0xDC2626@0.92",
        header_label="BREAKING NEWS",
        description="Scroll-stopping red broadcast banner with live newsroom ticker bar and crisp stark-white subtitles.",
    ),
    "cinematic_noir": ViralTemplate(
        id="cinematic_noir",
        name="Cinematic Dark Luxury",
        tagline="Obsidian & Brushed Gold",
        badge="NEW",
        layout_mode="cinematic",
        bg_hex="#07080D",
        accent_hex="#D4AF37",
        secondary_hex="#F8FAFC",
        subtitle_color="#F8FAFC",
        subtitle_bg="0x07080D@0.82",
        header_label="CINEMA CUT",
        description="Widescreen letterboxed storytelling framed on obsidian blur with brushed gold typography.",
    ),
    "cyber_gamer": ViralTemplate(
        id="cyber_gamer",
        name="Cyber Gamer HUD",
        tagline="Electric Cyan & Hot Magenta",
        badge="NEW",
        layout_mode="cyber",
        bg_hex="#060B19",
        accent_hex="#06B6D4",
        secondary_hex="#EC4899",
        subtitle_color="#22D3EE",
        subtitle_bg="0x060B19@0.88",
        header_label="PRO PLAY",
        description="Dual-glow cyan and magenta esports HUD frame built for clutch moments, jumpscares, and fast edits.",
    ),
}


def list_templates() -> list[ViralTemplate]:
    return list(TEMPLATES.values())


def get_template(template_id: str) -> ViralTemplate:
    if template_id not in TEMPLATES:
        raise KeyError(f"Unknown template '{template_id}'. Valid IDs: {list(TEMPLATES)}")
    return TEMPLATES[template_id]
