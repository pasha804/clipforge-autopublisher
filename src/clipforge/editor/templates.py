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
    "none": ViralTemplate(
        id="none",
        name="None (Clean Original)",
        tagline="Original Video · Zero Borders/Headers",
        badge="CLEAN",
        layout_mode="none",
        bg_hex="#000000",
        accent_hex="#FACC15",
        secondary_hex="#FFFFFF",
        subtitle_color="#FACC15",
        subtitle_bg="0x000000@0.0",
        header_label="",
        description="Pure original video with zero headers, borders, or overlays — adds only voice-synced captions and optional background music.",
    ),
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
    "hormozi_kinetic": ViralTemplate(
        id="hormozi_kinetic",
        name="Kinetic Bold Impact",
        tagline="Electric Lime · Hormozi Viral",
        badge="PRO",
        layout_mode="kinetic",
        bg_hex="#090C0A",
        accent_hex="#A3E635",
        secondary_hex="#FACC15",
        subtitle_color="#A3E635",
        subtitle_bg="0x090C0A@0.85",
        header_label="WATCH THIS",
        description="High-energy viral coaching aesthetic with punchy electric lime highlight pill and crisp active-word captions.",
    ),
    "apple_minimal": ViralTemplate(
        id="apple_minimal",
        name="Clean Creator Glass",
        tagline="Frosted Glass · Tech Editorial",
        badge="PRO",
        layout_mode="minimal",
        bg_hex="#0C0F14",
        accent_hex="#38BDF8",
        secondary_hex="#F8FAFC",
        subtitle_color="#38BDF8",
        subtitle_bg="0x0C0F14@0.82",
        header_label="INSIGHT",
        description="Apple-inspired frosted glass creator card with clean typography crafted for tech, coding, and tutorials.",
    ),
    "midnight_gold": ViralTemplate(
        id="midnight_gold",
        name="Midnight Gold Luxe",
        tagline="Obsidian & Amber Motivation",
        badge="PRO",
        layout_mode="motivation",
        bg_hex="#070709",
        accent_hex="#F59E0B",
        secondary_hex="#FDE68A",
        subtitle_color="#F59E0B",
        subtitle_bg="0x070709@0.86",
        header_label="DAILY WISDOM",
        description="Dramatic midnight amber luxury frame with warm golden light blooms built for motivation, finance, and storytelling.",
    ),
    "street_neon": ViralTemplate(
        id="street_neon",
        name="Street Neon Pop",
        tagline="Magenta & Electric Lime Energy",
        badge="NEW",
        layout_mode="street",
        bg_hex="#0C0714",
        accent_hex="#F43F5E",
        secondary_hex="#A3E635",
        subtitle_color="#F43F5E",
        subtitle_bg="0x0C0714@0.86",
        header_label="TRENDING NOW",
        description="High-energy magenta and electric lime streetwear typography built for comedy, reactions, and viral hooks.",
    ),
    "calm_editorial": ViralTemplate(
        id="calm_editorial",
        name="Calm Editorial Sage",
        tagline="Warm Ivory & Deep Sage Story",
        badge="NEW",
        layout_mode="calm",
        bg_hex="#0B1412",
        accent_hex="#6EE7B7",
        secondary_hex="#FEF3C7",
        subtitle_color="#FEF3C7",
        subtitle_bg="0x0B1412@0.85",
        header_label="REFLECTION",
        description="Serene emerald-sage and warm ivory serif aesthetic crafted for storytelling, reminders, and thoughtful essays.",
    ),
    "money_emerald": ViralTemplate(
        id="money_emerald",
        name="Wealth Emerald Grid",
        tagline="Finance & Business High-Trust",
        badge="NEW",
        layout_mode="finance",
        bg_hex="#06120D",
        accent_hex="#10B981",
        secondary_hex="#FBBF24",
        subtitle_color="#10B981",
        subtitle_bg="0x06120D@0.88",
        header_label="MONEY LESSON",
        description="Sharp dark emerald and gold wealth-media frame designed for finance, crypto, startups, and business advice.",
    ),
    "cinema_letterbox": ViralTemplate(
        id="cinema_letterbox",
        name="Anamorphic Film Bar",
        tagline="2.39:1 Widescreen Cinema Cut",
        badge="NEW",
        layout_mode="cinematic",
        bg_hex="#050507",
        accent_hex="#E5C07B",
        secondary_hex="#FFFFFF",
        subtitle_color="#E5C07B",
        subtitle_bg="0x050507@0.80",
        header_label="FEATURE CLIP",
        description="Sleek widescreen cinema letterbox bars with subtle champagne film accent and crisp subtitle readability.",
    ),
    "bold_impact_red": ViralTemplate(
        id="bold_impact_red",
        name="Bold Impact Red",
        tagline="Sports · Hot Takes · Debates",
        badge="NEW",
        layout_mode="impact_red",
        bg_hex="#100607",
        accent_hex="#EF4444",
        secondary_hex="#FACC15",
        subtitle_color="#FACC15",
        subtitle_bg="0x100607@0.88",
        header_label="HOT TAKE",
        description="Bold crimson debate badge with punchy impact lettering crafted for sports clips, reactions, and bold claims.",
    ),
}


def list_templates() -> list[ViralTemplate]:
    return list(TEMPLATES.values())


def get_template(template_id: str) -> ViralTemplate:
    if template_id not in TEMPLATES:
        raise KeyError(f"Unknown template '{template_id}'. Valid IDs: {list(TEMPLATES)}")
    return TEMPLATES[template_id]
