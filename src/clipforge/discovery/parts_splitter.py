"""Sequential Full-Video Parts Splitter (Mode 3) with sentence-boundary snapping & Part-numbered SEO."""

from clipforge.publisher.seo_pack import generate_seo_pack


def _fmt_hms(sec: float) -> str:
    total = max(0, int(sec))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def build_sequential_part_plans(
    total_duration: float,
    video_title: str,
    streamer: str = "Creator",
    game: str = "Series",
    category: str = "general",
    part_count: int = 0,
    part_duration_sec: float = 0.0,
    cues: list[dict] | None = None,
) -> list[dict]:
    """Split an entire video sequentially into exact N parts (2..12) or fixed-duration parts with zero AI clipping."""
    dur = max(10.0, float(total_duration or 60.0))

    if part_count and int(part_count) >= 2:
        n_parts = max(2, min(12, int(part_count)))
        raw_edges = [round(dur * i / n_parts, 2) for i in range(n_parts + 1)]
    elif part_duration_sec and float(part_duration_sec) >= 15.0:
        step = float(part_duration_sec)
        n_parts = max(1, min(12, int((dur + step - 0.1) // step)))
        raw_edges = [round(min(dur, i * step), 2) for i in range(n_parts)] + [round(dur, 2)]
    else:
        n_parts = max(2, min(6, int(round(dur / 90.0)) or 2))
        raw_edges = [round(dur * i / n_parts, 2) for i in range(n_parts + 1)]

    # Snap interior cut points to nearest transcript cue boundary (within ±6s) so speech isn't cut mid-word
    cue_ends = sorted({float(c.get("end_sec", 0.0)) for c in (cues or []) if float(c.get("end_sec", 0.0)) > 0})
    edges = [0.0]
    for target in raw_edges[1:-1]:
        chosen = target
        best_diff = 6.0
        for ce in cue_ends:
            if ce <= edges[-1] + 8.0 or ce >= dur - 8.0:
                continue
            diff = abs(ce - target)
            if diff < best_diff:
                best_diff = diff
                chosen = round(ce, 2)
        if chosen > edges[-1] + 5.0 and chosen < dur - 3.0:
            edges.append(chosen)
        else:
            edges.append(target)
    edges.append(round(dur, 2))

    actual_total = max(1, len(edges) - 1)
    clean_title = (video_title or game or "Full Video").strip()[:55]
    plans: list[dict] = []
    for idx in range(actual_total):
        s_sec = edges[idx]
        e_sec = max(s_sec + 5.0, edges[idx + 1])
        part_num = idx + 1
        tag = f"Part {part_num}/{actual_total}"
        hook = f"{clean_title} — {tag}"
        pack = generate_seo_pack(streamer=streamer, game=game or clean_title, hook=hook, category=category)
        yt_title = f"{clean_title} ({tag}) #Shorts"[:98]
        tiktok_cap = f"{tag} · {clean_title} — Follow for Part {min(actual_total, part_num + 1)}! {pack['tiktok_caption']}"[:2000]
        plans.append(
            {
                "clip_index": part_num,
                "part_label": tag,
                "is_part": True,
                "start_sec": round(s_sec, 2),
                "end_sec": round(min(dur, e_sec), 2),
                "start_hms": _fmt_hms(s_sec),
                "end_hms": _fmt_hms(min(dur, e_sec)),
                "duration_sec": round(min(dur, e_sec) - s_sec, 1),
                "viral_score": 92,
                "hook": f"{tag} · Watch till the end!",
                "header_top": f"{streamer.upper()} · {tag.upper()}",
                "header_main": f"{tag.upper()}  ·  {clean_title[:20].upper()}",
                "reason": f"Sequential {tag} covering { _fmt_hms(s_sec) } to { _fmt_hms(min(dur, e_sec)) }.",
                "youtube_title": yt_title,
                "youtube_description": f"{tag} of {clean_title}.\n\n{pack['youtube_description']}"[:4800],
                "tiktok_caption": tiktok_cap,
                "instagram_caption": tiktok_cap,
            }
        )
    return plans
