"""Zero-watermark X (`@slopwowtoon`) social growth kit:
1. Pillar 6 (Main): Image-only viral reply memes (strictly ZERO tweet text — the caption inside
   the reaction image says everything, zero watermarks).
2. Pillar 1: Watermark-free Discord reaction sticker drops (4-image waves + Link-in-Reply).
3. Pillar 5: 9-cast & 2-pet fandom engagement cards (Pet VS Battle, Caption This, 3x3 Cast Grid).

All assets are rendered locally at $0 cost via PIL in SlopWowToon's crisp pure-#FFFFFF
Sheet & Ink manga style, reusing existing comic cuts and 2.5-head chibi turnarounds.
"""

from __future__ import annotations

import json
import math
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from PIL import Image, ImageDraw, ImageFont

from wow_sloptoon.composer import (
    INK_BLACK,
    PURE_WHITE,
    clean_white_bg,
    draw_4x_rect_border,
    extract_art_bbox,
)
from wow_sloptoon.reaction_pack import (
    CURATED_STICKERS,
    StickerSpec,
    _extract_source_art,
    _load_sticker_display_font,
    build_reaction_packs,
)
from wow_sloptoon.ref_composer import _crop_front_view
from wow_sloptoon.x_branding import (
    EDITORIAL_BLUE,
    EDITORIAL_INK,
    EDITORIAL_MUTED,
    EDITORIAL_SURFACE,
    _crop_art_tight,
    _load_editorial_font,
)

REPLY_MEME_SIZE: int = 768
REPLY_MEME_SUPERSAMPLE: int = 2

ACCENT_PALETTE: dict[str, tuple[int, int, int]] = {
    "red": (239, 68, 68),
    "crimson": (220, 38, 38),
    "blue": (14, 165, 233),
    "royal": (37, 99, 235),
    "purple": (147, 51, 234),
    "indigo": (99, 102, 241),
    "green": (22, 163, 74),
    "emerald": (16, 185, 129),
    "gold": (245, 158, 11),
    "orange": (234, 88, 12),
    "pink": (236, 72, 153),
    "dark": (30, 41, 59),
}


@dataclass(frozen=True)
class ExtraReplyMemeSpec:
    """Extra viral X-reply reaction memes tailored for zero-text image replies under WoW threads."""

    order: int
    id: str
    caption: str
    sources: tuple[str, ...]
    accent_rgb: tuple[int, int, int]
    when_to_use: str


EXTRA_REPLY_MEMES: tuple[ExtraReplyMemeSpec, ...] = (
    ExtraReplyMemeSpec(
        order=21,
        id="blame_hunter",
        caption="BLAME THE\nHUNTER",
        sources=("episode_bot:en023:page_2.jpg",),
        accent_rgb=(21, 128, 61),
        when_to_use="Dungeon pull drama, pet aggro, or unexplained wipe clips.",
    ),
    ExtraReplyMemeSpec(
        order=22,
        id="healer_diff",
        caption="HEALER\nDIFF",
        sources=("episode_bot:en017:page_2.jpg",),
        accent_rgb=(147, 51, 234),
        when_to_use="Clutch heal saves or salty healer-blame debates.",
    ),
    ExtraReplyMemeSpec(
        order=23,
        id="tank_diff",
        caption="TANK\nDIFF",
        sources=("assets/style_master_ep077.jpg", "assets/x_branding/showcase_paladin.jpg"),
        accent_rgb=(245, 158, 11),
        when_to_use="Smug tank clips, bubble-hearth escapes, or main-character tanks.",
    ),
    ExtraReplyMemeSpec(
        order=24,
        id="classic_exp",
        caption="CLASSIC\nEXPERIENCE",
        sources=("assets/style_master_ep025.jpg", "assets/x_branding/showcase_dice.jpg"),
        accent_rgb=(22, 163, 74),
        when_to_use="Absurd RNG, loot drama, or peak nostalgic Classic chaos.",
    ),
    ExtraReplyMemeSpec(
        order=25,
        id="not_my_fault",
        caption="NOT MY\nFAULT",
        sources=("assets/x_branding/showcase_warlock.png", "episode_bot:en011:page_2.jpg"),
        accent_rgb=(99, 102, 241),
        when_to_use="Accidental pulls, ninja-asspull confessions, or guild blame games.",
    ),
    ExtraReplyMemeSpec(
        order=26,
        id="vendored_it",
        caption="VENDORED\nIT :)",
        sources=("episode_bot:en023:page_2.jpg",),
        accent_rgb=(234, 88, 12),
        when_to_use="Loot ninja stories, BoE greed rolls, or tragic disenchant clips.",
    ),
    ExtraReplyMemeSpec(
        order=27,
        id="need_roll",
        caption="NEED?",
        sources=("assets/style_master_ep025.jpg", "assets/x_branding/showcase_dice.jpg"),
        accent_rgb=(217, 119, 6),
        when_to_use="Someone flexing a shiny BiS drop or rare mount screenshot.",
    ),
    ExtraReplyMemeSpec(
        order=28,
        id="absolute_wipe",
        caption="ABSOLUTE\nWIPE",
        sources=("episode_bot:en018:page_2.jpg",),
        accent_rgb=(220, 38, 38),
        when_to_use="Raid disaster clips, bad boss pulls, or patch-day chaos.",
    ),
)


CAST_GRID_SPECS: tuple[tuple[str, str, str], ...] = (
    ("orc_warrior", "WARRIOR", "RAGE PULLS"),
    ("undead_paladin", "PALADIN", "BUBBLE HEARTH"),
    ("tauren_druid", "DRUID", "NEED 100"),
    ("dwarf_hunter", "HUNTER", "HUNTER LOOT"),
    ("gnome_rogue", "ROGUE", "VANISHES FIRST"),
    ("nightelf_priest", "PRIEST", "NO HEALS :)"),
    ("skyborne_mage", "MAGE", "ALWAYS OOM"),
    ("troll_shaman", "SHAMAN", "FORGOT TOTEM"),
    ("human_warlock", "WARLOCK", "NO SUMMONS"),
)


def _fit_multiline_display_font(
    draw: ImageDraw.ImageDraw,
    lines: Sequence[str],
    locale_code: str,
    max_width: int,
    max_total_height: int,
    *,
    max_size: int = 160,
    min_size: int = 58,
    stroke_width: int = 16,
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, int]:
    """Choose the largest bold display font where all `lines` fit `max_width` and `max_total_height`."""
    clean_lines = [ln.strip() for ln in lines if ln.strip()] or ["..."]
    for size in range(max_size, min_size - 1, -4):
        font = _load_sticker_display_font(size, locale_code)
        widths: list[int] = []
        heights: list[int] = []
        for ln in clean_lines:
            bb = draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_width)
            widths.append(bb[2] - bb[0])
            heights.append(bb[3] - bb[1])
        gap = max(8, int(round(size * 0.14)))
        total_h = sum(heights) + gap * max(0, len(clean_lines) - 1)
        if max(widths) <= max_width and total_h <= max_total_height:
            return font, gap
    fallback_font = _load_sticker_display_font(min_size, locale_code)
    return fallback_font, max(8, int(round(min_size * 0.14)))


def render_reply_meme_png(
    art: Image.Image,
    caption: str,
    out_path: Path,
    *,
    accent_rgb: tuple[int, int, int] = (239, 68, 68),
    locale_code: str = "en",
    size: int = REPLY_MEME_SIZE,
) -> Path:
    """Render a crisp, ZERO-watermark square X reply meme PNG (1~2 bold caption lines + chibi art).

    Designed for image-only X replies (tweet text = "") where the caption inside the image
    delivers the entire punchline cleanly even at mobile timeline thumbnail scale.
    """
    ss = REPLY_MEME_SUPERSAMPLE
    canvas_sz = int(size) * ss
    canvas = Image.new("RGBA", (canvas_sz, canvas_sz), (*PURE_WHITE, 255))
    draw = ImageDraw.Draw(canvas)

    pad_outer = int(round(canvas_sz * 0.022))
    border_w = max(6, int(round(canvas_sz * 0.006)))
    corner_r = int(round(canvas_sz * 0.045))

    lines = [ln.strip() for ln in (caption or "").replace("\\n", "\n").splitlines() if ln.strip()]
    if not lines:
        lines = ["..."]
    lines = lines[:2]

    cleaned = clean_white_bg(art.convert("RGB"))
    bb = extract_art_bbox(cleaned, threshold=246)
    if bb is not None:
        cleaned = cleaned.crop(bb)

    inner_top = pad_outer + border_w
    inner_bot = canvas_sz - pad_outer - border_w
    inner_w = canvas_sz - 2 * (pad_outer + border_w)
    inner_h = inner_bot - inner_top

    caption_band_ratio = 0.27 if len(lines) >= 2 else 0.20
    caption_band = int(round(inner_h * caption_band_ratio))

    max_w = int(inner_w * 0.94)
    max_h = inner_h - caption_band - int(round(canvas_sz * 0.012))
    scale = min(max_w / max(1, cleaned.width), max_h / max(1, cleaned.height))
    nw = max(1, int(round(cleaned.width * scale)))
    nh = max(1, int(round(cleaned.height * scale)))
    resized = cleaned.resize((nw, nh), Image.Resampling.LANCZOS)

    bottom_strip = resized.crop((0, max(0, nh - 4), nw, nh))
    bot_is_flush = extract_art_bbox(bottom_strip, threshold=242) is not None and (nw / max(1, nh)) > 0.72

    px = (canvas_sz - nw) // 2
    if bot_is_flush:
        py = inner_bot - nh
    else:
        py = inner_top + caption_band + max(0, (max_h - nh) // 2)

    art_layer = Image.new("RGBA", (canvas_sz, canvas_sz), (*PURE_WHITE, 255))
    art_layer.paste(resized, (px, py))

    frame_mask = Image.new("L", (canvas_sz, canvas_sz), 0)
    mask_draw = ImageDraw.Draw(frame_mask)
    mask_draw.rounded_rectangle(
        (pad_outer, pad_outer, canvas_sz - pad_outer, canvas_sz - pad_outer),
        radius=corner_r,
        fill=255,
    )
    canvas.paste(art_layer, (0, 0), mask=frame_mask)

    # Render bold double-outlined comic caption (1~2 lines) in upper band — ZERO watermark anywhere
    stroke_w = max(14, int(round(canvas_sz * 0.013)))
    font, line_gap = _fit_multiline_display_font(
        draw,
        lines,
        locale_code,
        max_width=int(inner_w * 0.90),
        max_total_height=int(caption_band * 0.92),
        max_size=int(round(canvas_sz * (0.115 if len(lines) == 1 else 0.095))),
        min_size=int(round(canvas_sz * 0.048)),
        stroke_width=stroke_w,
    )
    line_boxes = [draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w) for ln in lines]
    total_text_h = sum(b[3] - b[1] for b in line_boxes) + line_gap * max(0, len(lines) - 1)

    avail_top = inner_top + int(round(canvas_sz * 0.018))
    avail_bot = max(avail_top + total_text_h + 6, py - int(round(canvas_sz * 0.014)))
    ideal_top = avail_top + (avail_bot - avail_top - total_text_h) // 2
    max_top = inner_top + int(round(inner_h * 0.16))
    cur_y = min(ideal_top, max_top)

    shadow_dx = max(5, int(round(canvas_sz * 0.005)))
    shadow_dy = max(7, int(round(canvas_sz * 0.007)))
    halo_extra = max(6, int(round(canvas_sz * 0.006)))

    for ln, tb in zip(lines, line_boxes):
        tw = tb[2] - tb[0]
        th = tb[3] - tb[1]
        tx = (canvas_sz - tw) // 2 - tb[0]
        ty = cur_y - tb[1]
        draw.text(
            (tx, ty),
            ln,
            font=font,
            fill=(*PURE_WHITE, 255),
            stroke_width=stroke_w + halo_extra,
            stroke_fill=(*PURE_WHITE, 255),
        )
        draw.text(
            (tx + shadow_dx, ty + shadow_dy),
            ln,
            font=font,
            fill=(*INK_BLACK, 175),
            stroke_width=stroke_w,
            stroke_fill=(*INK_BLACK, 175),
        )
        draw.text(
            (tx, ty),
            ln,
            font=font,
            fill=(*accent_rgb, 255),
            stroke_width=stroke_w,
            stroke_fill=(*INK_BLACK, 255),
        )
        cur_y += th + line_gap

    # Crisp manga panel border (no watermark!)
    draw.rounded_rectangle(
        (pad_outer, pad_outer, canvas_sz - pad_outer, canvas_sz - pad_outer),
        radius=corner_r,
        outline=(*INK_BLACK, 255),
        width=border_w,
    )

    final_rgb = Image.new("RGB", (canvas_sz, canvas_sz), PURE_WHITE)
    final_rgb.paste(canvas, mask=canvas.getchannel("A"))
    final_out = final_rgb.resize((size, size), Image.Resampling.LANCZOS)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    final_out.save(out_path, format="PNG", optimize=True)
    return out_path


def resolve_base_art(project_root: Path, *, base_id: str | None = None, image_path: Path | None = None) -> tuple[Image.Image, tuple[int, int, int]]:
    """Resolve artwork and default accent color from a sticker/reply ID or arbitrary image file."""
    root = Path(project_root)
    if image_path is not None:
        p = Path(image_path).expanduser()
        if not p.is_absolute():
            p = (root / p).resolve()
        if not p.exists():
            raise FileNotFoundError(f"Base image not found: {p}")
        with Image.open(p) as raw:
            return clean_white_bg(raw.convert("RGB")), ACCENT_PALETTE["red"]

    key = (base_id or "").strip().lower()
    if not key:
        raise ValueError("Provide either `base_id` (e.g. 'who_pulled') or `image_path`.")

    for spec in CURATED_STICKERS:
        if spec.id == key:
            art = _extract_source_art(spec, root)
            if art is not None:
                return art, spec.accent_rgb
    for extra in EXTRA_REPLY_MEMES:
        if extra.id == key:
            probe = StickerSpec(
                order=extra.order,
                id=extra.id,
                episode_number=0,
                cast_id="",
                sources=extra.sources,
                accent_rgb=extra.accent_rgb,
                captions={"en": extra.caption},
            )
            art = _extract_source_art(probe, root)
            if art is not None:
                return art, extra.accent_rgb

    # Allow referencing any cast/pet turnaround ID directly (front-view cropped)
    turnaround = root / "assets" / "turnarounds" / f"{key}.jpg"
    if turnaround.exists():
        with Image.open(turnaround) as raw:
            return clean_white_bg(_crop_front_view(raw)), ACCENT_PALETTE["blue"]

    available = [s.id for s in CURATED_STICKERS] + [e.id for e in EXTRA_REPLY_MEMES]
    raise KeyError(f"Unknown base_id {base_id!r}. Available IDs: {', '.join(available)}")


def _render_reply_contact_sheet(
    items: Sequence[tuple[str, str, Path]],
    out_path: Path,
    *,
    cols: int = 4,
    thumb_sz: int = 240,
) -> Path:
    """Render a quick-reference visual index of all ready-to-throw zero-text X reply memes."""
    pad = 24
    gap = 18
    label_h = 34
    header_h = 74
    rows = max(1, math.ceil(len(items) / cols))
    w = pad * 2 + cols * thumb_sz + (cols - 1) * gap
    h = header_h + pad + rows * (thumb_sz + label_h) + (rows - 1) * gap + pad

    canvas = Image.new("RGB", (w, h), PURE_WHITE)
    d = ImageDraw.Draw(canvas)
    f_title = _load_editorial_font(28, style="black")
    f_sub = _load_editorial_font(15, style="mono")
    f_lbl = _load_editorial_font(14, style="mono")

    d.text((pad, 18), "SLOPWOWTOON · IMAGE-ONLY X REPLY ARSENAL (0 TEXT · 0 WATERMARK)", font=f_title, fill=EDITORIAL_INK)
    d.text((pad, 52), "Drop 1 PNG with EMPTY tweet text under viral WoW Classic threads.", font=f_sub, fill=EDITORIAL_MUTED)

    for idx, (fname, caption, path) in enumerate(items):
        r, c = divmod(idx, cols)
        x0 = pad + c * (thumb_sz + gap)
        y0 = header_h + pad + r * (thumb_sz + label_h + gap)
        if path.exists():
            with Image.open(path) as im:
                th = im.convert("RGB").resize((thumb_sz, thumb_sz), Image.Resampling.LANCZOS)
            canvas.paste(th, (x0, y0))
        short = f"{fname.removesuffix('.png')}".strip()
        d.text((x0 + 4, y0 + thumb_sz + 8), short[:30], font=f_lbl, fill=EDITORIAL_INK)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)
    return out_path


def build_reply_meme_arsenal(project_root: Path, *, out_dir: Path | None = None) -> dict[str, Any]:
    """Build all 28 zero-watermark 768x768 X reply memes + visual contact sheet."""
    root = Path(project_root)
    target_dir = Path(out_dir) if out_dir is not None else (root / "data" / "x_kit" / "reply_memes")
    target_dir.mkdir(parents=True, exist_ok=True)

    built_items: list[dict[str, Any]] = []
    sheet_entries: list[tuple[str, str, Path]] = []

    for spec in CURATED_STICKERS:
        art = _extract_source_art(spec, root)
        if art is None:
            continue
        cap = spec.captions["en"]
        fname = f"{spec.order:02d}_{spec.id}.png"
        out_p = target_dir / fname
        render_reply_meme_png(art, cap, out_p, accent_rgb=spec.accent_rgb, locale_code="en")
        built_items.append({"order": spec.order, "id": spec.id, "caption": cap, "path": str(out_p), "text": ""})
        sheet_entries.append((fname, cap, out_p))

    for extra in EXTRA_REPLY_MEMES:
        probe = StickerSpec(
            order=extra.order,
            id=extra.id,
            episode_number=0,
            cast_id="",
            sources=extra.sources,
            accent_rgb=extra.accent_rgb,
            captions={"en": extra.caption},
        )
        art = _extract_source_art(probe, root)
        if art is None:
            continue
        fname = f"{extra.order:02d}_{extra.id}.png"
        out_p = target_dir / fname
        render_reply_meme_png(art, extra.caption, out_p, accent_rgb=extra.accent_rgb, locale_code="en")
        built_items.append(
            {
                "order": extra.order,
                "id": extra.id,
                "caption": extra.caption.replace("\n", " "),
                "when_to_use": extra.when_to_use,
                "path": str(out_p),
                "text": "",
            }
        )
        sheet_entries.append((fname, extra.caption, out_p))

    sheet_path = _render_reply_contact_sheet(sheet_entries, target_dir / "CONTACT_SHEET.png")
    manifest = {
        "rule": "IMAGE-ONLY X REPLIES: tweet text MUST be empty (''). Zero watermarks.",
        "count": len(built_items),
        "contact_sheet": str(sheet_path),
        "items": built_items,
    }
    (target_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


# ---------------------------------------------------------------------------
# Pillar 5: Fandom Engagement Cards (9 Cast + 2 Pets — 0 Watermark, $0 PIL)
# ---------------------------------------------------------------------------

def _paste_contain_clean(
    canvas: Image.Image,
    art: Image.Image,
    rect: tuple[int, int, int, int],
    *,
    pad_px: int = 16,
    bottom_anchor: bool = False,
) -> None:
    x0, y0, x1, y1 = rect
    pw, ph = x1 - x0, y1 - y0
    cleaned = _crop_art_tight(art, pad_ratio=0.02)
    avail_w = max(16, pw - pad_px * 2)
    avail_h = max(16, ph - pad_px * 2)
    scale = min(avail_w / max(1, cleaned.width), avail_h / max(1, cleaned.height))
    nw = max(1, int(round(cleaned.width * scale)))
    nh = max(1, int(round(cleaned.height * scale)))
    resized = clean_white_bg(cleaned.resize((nw, nh), Image.Resampling.LANCZOS))
    px = x0 + (pw - nw) // 2
    py = (y1 - nh - pad_px // 2) if bottom_anchor else (y0 + (ph - nh) // 2)
    canvas.paste(resized, (px, py))


def render_pet_battle_card(project_root: Path, out_path: Path) -> Path:
    """Render a 1200x900 (4:3) Raid Pocket Pet Battle card: Baby Bear vs Voidwalker (zero watermark)."""
    root = Path(project_root)
    bear_path = root / "assets" / "turnarounds" / "hunter_bear.jpg"
    void_path = root / "assets" / "turnarounds" / "warlock_voidwalker.jpg"
    if not bear_path.exists() or not void_path.exists():
        raise FileNotFoundError("Missing companion turnarounds (hunter_bear.jpg / warlock_voidwalker.jpg).")

    with Image.open(bear_path) as rb:
        bear_art = _crop_front_view(rb)
    with Image.open(void_path) as rv:
        void_art = _crop_front_view(rv)

    w, h = 1200, 900
    pad = 48
    gap = 26
    canvas = Image.new("RGB", (w, h), PURE_WHITE)
    d = ImageDraw.Draw(canvas)

    f_kicker = _load_editorial_font(18, style="mono")
    f_title = _load_editorial_font(52, style="black")
    f_name = _load_editorial_font(30, style="black")
    f_sub = _load_editorial_font(20, style="regular")
    f_vs = _load_editorial_font(38, style="black")

    kicker = "RAID POCKET PET SHOWDOWN"
    kw = d.textlength(kicker, font=f_kicker)
    d.text((round((w - kw) / 2), 36), kicker, font=f_kicker, fill=EDITORIAL_MUTED)

    title = "WHO HOLDS AGGRO BETTER?"
    tw = d.textlength(title, font=f_title)
    d.text((round((w - tw) / 2), 68), title, font=f_title, fill=EDITORIAL_INK)

    panel_top = 158
    panel_bot = h - 54
    panel_w = (w - pad * 2 - gap) // 2
    left_rect = (pad, panel_top, pad + panel_w, panel_bot)
    right_rect = (pad + panel_w + gap, panel_top, w - pad, panel_bot)

    label_band_h = 124
    # Left panel: Baby Bear
    _paste_contain_clean(
        canvas,
        bear_art,
        (left_rect[0] + 12, left_rect[1] + 16, left_rect[2] - 12, left_rect[3] - label_band_h),
        pad_px=18,
    )
    d.rectangle([left_rect[0], left_rect[3] - label_band_h, left_rect[2], left_rect[3]], fill=EDITORIAL_SURFACE)
    d.line([(left_rect[0], left_rect[3] - label_band_h), (left_rect[2], left_rect[3] - label_band_h)], fill=EDITORIAL_INK, width=2)
    lcx = (left_rect[0] + left_rect[2]) / 2
    n1 = "BABY BEAR"
    d.text((round(lcx - d.textlength(n1, font=f_name) / 2), left_rect[3] - label_band_h + 22), n1, font=f_name, fill=(21, 128, 61))
    s1 = "Hunter · Pulls extra packs with love"
    d.text((round(lcx - d.textlength(s1, font=f_sub) / 2), left_rect[3] - label_band_h + 68), s1, font=f_sub, fill=EDITORIAL_MUTED)
    draw_4x_rect_border(canvas, left_rect, stroke_px=3.0, color=EDITORIAL_INK)

    # Right panel: Voidwalker
    _paste_contain_clean(
        canvas,
        void_art,
        (right_rect[0] + 12, right_rect[1] + 16, right_rect[2] - 12, right_rect[3] - label_band_h),
        pad_px=18,
    )
    d.rectangle([right_rect[0], right_rect[3] - label_band_h, right_rect[2], right_rect[3]], fill=EDITORIAL_SURFACE)
    d.line([(right_rect[0], right_rect[3] - label_band_h), (right_rect[2], right_rect[3] - label_band_h)], fill=EDITORIAL_INK, width=2)
    rcx = (right_rect[0] + right_rect[2]) / 2
    n2 = "VOIDWALKER"
    d.text((round(rcx - d.textlength(n2, font=f_name) / 2), right_rect[3] - label_band_h + 22), n2, font=f_name, fill=(124, 58, 237))
    s2 = "Warlock · Sweats louder than the tank"
    d.text((round(rcx - d.textlength(s2, font=f_sub) / 2), right_rect[3] - label_band_h + 68), s2, font=f_sub, fill=EDITORIAL_MUTED)
    draw_4x_rect_border(canvas, right_rect, stroke_px=3.0, color=EDITORIAL_INK)

    # Crisp 4x supersampled circular VS badge centered between panels
    cx = w // 2
    cy = panel_top + (panel_bot - label_band_h - panel_top) // 2
    r = 46
    ss = 4
    badge_sz = (r * 2 + 24) * ss
    badge = Image.new("RGBA", (badge_sz, badge_sz), (0, 0, 0, 0))
    bd = ImageDraw.Draw(badge)
    bc = badge_sz // 2
    outer_r = (r + 5) * ss
    inner_r = r * ss
    bd.ellipse([bc - outer_r, bc - outer_r, bc + outer_r, bc + outer_r], fill=(*PURE_WHITE, 255))
    bd.ellipse([bc - inner_r, bc - inner_r, bc + inner_r, bc + inner_r], fill=(*EDITORIAL_INK, 255))
    badge_ds = badge.resize((badge_sz // ss, badge_sz // ss), Image.Resampling.LANCZOS)
    canvas.paste(badge_ds, (cx - badge_ds.width // 2, cy - badge_ds.height // 2), mask=badge_ds)

    vb = d.textbbox((0, 0), "VS", font=f_vs)
    vw, vh = vb[2] - vb[0], vb[3] - vb[1]
    d.text((round(cx - vw / 2 - vb[0]), round(cy - vh / 2 - vb[1])), "VS", font=f_vs, fill=PURE_WHITE)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)
    return out_path


def render_caption_this_card(
    art: Image.Image,
    out_path: Path,
    *,
    header: str = "CAPTION THIS",
    subline: str = "BEST REPLY BECOMES THE REAL PANEL",
    bubble_prompt: str = "?",
) -> Path:
    """Render a 1080x1080 square 'Caption This' comic card with a crisp empty speech bubble (zero watermark)."""
    w, h = 1080, 1080
    pad = 48
    canvas = Image.new("RGB", (w, h), PURE_WHITE)
    d = ImageDraw.Draw(canvas)

    f_sub = _load_editorial_font(18, style="mono")
    f_hdr = _load_editorial_font(54, style="black")
    f_q = _load_editorial_font(66, style="black")

    sw = d.textlength(subline, font=f_sub)
    d.text((round((w - sw) / 2), 36), subline, font=f_sub, fill=EDITORIAL_MUTED)
    hw = d.textlength(header, font=f_hdr)
    d.text((round((w - hw) / 2), 68), header, font=f_hdr, fill=EDITORIAL_INK)

    panel_rect = (pad, 152, w - pad, h - pad)
    px0, py0, px1, py1 = panel_rect
    pw, ph = px1 - px0, py1 - py0

    # Place chibi art large in lower 62% of the panel, flush cleanly to bottom border
    cleaned = _crop_art_tight(art, pad_ratio=0.01)
    art_max_w = int(pw * 0.88)
    art_max_h = int(ph * 0.62)
    scale = min(art_max_w / max(1, cleaned.width), art_max_h / max(1, cleaned.height))
    nw = max(1, int(round(cleaned.width * scale)))
    nh = max(1, int(round(cleaned.height * scale)))
    resized = clean_white_bg(cleaned.resize((nw, nh), Image.Resampling.LANCZOS))
    ax = px0 + (pw - nw) // 2
    ay = py1 - nh - 6
    canvas.paste(resized, (ax, ay))

    # Draw 4x supersampled crisp manga speech bubble above character with downward pointer tail
    ss = 4
    b_layer = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    bd = ImageDraw.Draw(b_layer)

    bx0, by0 = px0 + 110, py0 + 36
    bx1, by1 = px1 - 110, min(ay - 28, py0 + 270)
    if by1 - by0 < 150:
        by1 = by0 + 165
    bcx = (bx0 + bx1) // 2
    tail_tip_y = min(ay + 18, by1 + 64)
    tail_poly = [
        ((bcx - 24) * ss, (by1 - 14) * ss),
        ((bcx + 28) * ss, (by1 - 14) * ss),
        ((bcx - 6) * ss, tail_tip_y * ss),
    ]
    stroke = 4 * ss
    # Outer stroke for tail + oval
    bd.polygon(tail_poly, fill=(*PURE_WHITE, 255), outline=(*INK_BLACK, 255))
    # Thicker clean border on tail sides
    bd.line([tail_poly[0], tail_poly[2]], fill=(*INK_BLACK, 255), width=stroke)
    bd.line([tail_poly[1], tail_poly[2]], fill=(*INK_BLACK, 255), width=stroke)
    bd.ellipse([bx0 * ss, by0 * ss, bx1 * ss, by1 * ss], fill=(*PURE_WHITE, 255), outline=(*INK_BLACK, 255), width=stroke)
    # Erase interior seam where tail meets oval
    bd.polygon(
        [
            ((bcx - 19) * ss, (by1 - 18) * ss),
            ((bcx + 22) * ss, (by1 - 18) * ss),
            ((bcx - 5) * ss, (tail_tip_y - 10) * ss),
        ],
        fill=(*PURE_WHITE, 255),
    )

    b_ds = b_layer.resize((w, h), Image.Resampling.LANCZOS)
    canvas.paste(b_ds, (0, 0), mask=b_ds)

    if bubble_prompt:
        qb = d.textbbox((0, 0), bubble_prompt, font=f_q)
        qw, qh = qb[2] - qb[0], qb[3] - qb[1]
        qx = round((bx0 + bx1) / 2 - qw / 2 - qb[0])
        qy = round((by0 + by1) / 2 - qh / 2 - qb[1])
        d.text((qx, qy), bubble_prompt, font=f_q, fill=(205, 208, 214))

    draw_4x_rect_border(canvas, panel_rect, stroke_px=3.5, color=EDITORIAL_INK)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)
    return out_path


def render_cast_crime_grid_card(project_root: Path, out_path: Path) -> Path:
    """Render a 1080x1260 3x3 all-9-cast 'Which Dungeon Crime Are You?' fandom grid (zero watermark)."""
    root = Path(project_root)
    turn_dir = root / "assets" / "turnarounds"

    w, h = 1080, 1260
    pad_x = 44
    gap = 16
    canvas = Image.new("RGB", (w, h), PURE_WHITE)
    d = ImageDraw.Draw(canvas)

    f_kicker = _load_editorial_font(17, style="mono")
    f_title = _load_editorial_font(44, style="black")
    f_role = _load_editorial_font(15, style="mono")
    f_crime = _load_editorial_font(21, style="black")

    kicker = "SLOPWOWTOON · 9-CLASS DUNGEON ARCHETYPES"
    d.text((round((w - d.textlength(kicker, font=f_kicker)) / 2), 32), kicker, font=f_kicker, fill=EDITORIAL_MUTED)

    title = "WHICH ONE ARE YOU IN A PUG?"
    d.text((round((w - d.textlength(title, font=f_title)) / 2), 62), title, font=f_title, fill=EDITORIAL_INK)

    grid_top = 138
    grid_bot = h - 42
    cell_w = (w - pad_x * 2 - gap * 2) // 3
    cell_h = (grid_bot - grid_top - gap * 2) // 3
    footer_h = 68

    for idx, (cast_id, role_label, crime_label) in enumerate(CAST_GRID_SPECS):
        r, c = divmod(idx, 3)
        x0 = pad_x + c * (cell_w + gap)
        y0 = grid_top + r * (cell_h + gap)
        x1 = x0 + cell_w
        y1 = y0 + cell_h

        tpath = turn_dir / f"{cast_id}.jpg"
        if tpath.exists():
            with Image.open(tpath) as raw:
                front = _crop_front_view(raw)
            _paste_contain_clean(
                canvas,
                front,
                (x0 + 8, y0 + 8, x1 - 8, y1 - footer_h - 4),
                pad_px=6,
                bottom_anchor=True,
            )

        d.rectangle([x0, y1 - footer_h, x1, y1], fill=EDITORIAL_SURFACE)
        d.line([(x0, y1 - footer_h), (x1, y1 - footer_h)], fill=EDITORIAL_INK, width=2)
        cx = (x0 + x1) / 2
        d.text(
            (round(cx - d.textlength(role_label, font=f_role) / 2), y1 - footer_h + 10),
            role_label,
            font=f_role,
            fill=EDITORIAL_BLUE,
        )
        d.text(
            (round(cx - d.textlength(crime_label, font=f_crime) / 2), y1 - footer_h + 34),
            crime_label,
            font=f_crime,
            fill=EDITORIAL_INK,
        )
        draw_4x_rect_border(canvas, (x0, y0, x1, y1), stroke_px=2.5, color=EDITORIAL_INK)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)
    return out_path


# ---------------------------------------------------------------------------
# Pillar 1 & 5 Campaign Bundle Builder (`data/x_kit/campaigns/`)
# ---------------------------------------------------------------------------

def build_x_social_kit(project_root: Path) -> dict[str, Any]:
    """Build all 3 approved X growth toolkits ($0 local PIL, zero watermarks):

    - `data/x_kit/reply_memes/`: 28 zero-text image-only viral reply memes + contact sheet
    - `data/x_kit/campaigns/sticker_drop_01..02`: 4-image watermark-free Discord sticker drops (Link-in-Reply)
    - `data/x_kit/campaigns/fandom_*`: Pet VS Battle, Caption This (Warlock/Paladin), 3x3 Cast Grid
    """
    root = Path(project_root)

    # Ensure watermark-free stickers exist locally before copying into sticker_drop waves
    en_sticker_dir = root / "data" / "reaction_pack" / "en"
    if not (en_sticker_dir / "slopwow_en_01_oom.png").exists():
        build_reaction_packs(root, site_dir=None, locales=("en",), persist_local_pack=True)

    reply_manifest = build_reply_meme_arsenal(root)

    camp_root = root / "data" / "x_kit" / "campaigns"
    camp_root.mkdir(parents=True, exist_ok=True)

    campaigns: dict[str, dict[str, Any]] = {}

    # --- Pillar 1: Discord Reaction Sticker Drop Wave 1 & Wave 2 (ZERO watermarks!) ---
    drop_waves = (
        (
            "sticker_drop_01",
            "Discord Reaction Sticker Drop — Wave 1",
            (
                "slopwow_en_01_oom.png",
                "slopwow_en_03_no_heals.png",
                "slopwow_en_07_who_pulled.png",
                "slopwow_en_06_need_100.png",
            ),
            (
                "Made 20 free WoW Classic chibi reaction stickers for guild Discords "
                "(zero watermarks, clean PNGs).\n\n"
                "Steal whatever you want — OOM, NO HEALS, WHO PULLED, NEED 100 + 16 more 👇"
            ),
            (
                "All 20 free PNGs + textless emoji pack (1-click copy or ZIP):\n"
                "https://slopwow.github.io/en/stickers.html"
            ),
        ),
        (
            "sticker_drop_02",
            "Discord Reaction Sticker Drop — Wave 2",
            (
                "slopwow_en_02_wipe.png",
                "slopwow_en_11_skill_issue.png",
                "slopwow_en_12_hunter_loot.png",
                "slopwow_en_04_all_good.png",
            ),
            (
                "4 more watermark-free WoW Classic reaction stickers for your guild Discord.\n\n"
                "WIPE, SKILL ISSUE, HUNTER LOOT, and ALL GOOD — right-click save or grab the full 20-pack below 👇"
            ),
            (
                "Full 20-sticker pack + textless custom Discord emojis (free):\n"
                "https://slopwow.github.io/en/stickers.html"
            ),
        ),
    )

    for cid, title, files, main_text, reply_text in drop_waves:
        cdir = camp_root / cid
        cdir.mkdir(parents=True, exist_ok=True)
        copied: list[str] = []
        for idx, fn in enumerate(files, start=1):
            src = en_sticker_dir / fn
            if src.exists():
                dst = cdir / f"{idx}_{fn}"
                shutil.copy2(src, dst)
                copied.append(str(dst))
        campaigns[cid] = {
            "campaign_id": cid,
            "kind": "sticker_drop",
            "title": title,
            "text": main_text,
            "reply_text": reply_text,
            "image_paths": copied,
        }

    # --- Pillar 5: Fandom Engagement Campaigns (0 links in main post, 0 watermarks!) ---
    pet_path = render_pet_battle_card(root, camp_root / "fandom_pet_battle" / "pet_battle.png")
    campaigns["fandom_pet_battle"] = {
        "campaign_id": "fandom_pet_battle",
        "kind": "fandom",
        "title": "Raid Pocket Pet Battle: Baby Bear vs Voidwalker",
        "text": (
            "Be honest. Who are you trusting to hold aggro in a WoW Classic pug?\n\n"
            "🐻 Baby Bear\n"
            "🟣 Voidwalker"
        ),
        "reply_text": "",
        "image_paths": [str(pet_path)],
    }

    warlock_src = root / "assets" / "x_branding" / "showcase_warlock.png"
    if warlock_src.exists():
        with Image.open(warlock_src) as rw:
            cap_warlock_path = render_caption_this_card(
                rw,
                camp_root / "fandom_caption_warlock" / "caption_this_warlock.png",
                header="CAPTION THIS",
                subline="WHAT DID PARTY CHAT JUST SAY?",
            )
        campaigns["fandom_caption_warlock"] = {
            "campaign_id": "fandom_caption_warlock",
            "kind": "fandom",
            "title": "Caption This: Panicked Warlock & Voidwalker",
            "text": "What did party chat just say?\n\nBest reply gets turned into the real speech bubble.",
            "reply_text": "",
            "image_paths": [str(cap_warlock_path)],
        }

    paladin_src = root / "assets" / "style_master_ep077.jpg"
    if paladin_src.exists():
        with Image.open(paladin_src) as rp:
            cap_paladin_path = render_caption_this_card(
                rp,
                camp_root / "fandom_caption_paladin" / "caption_this_paladin.png",
                header="CAPTION THIS",
                subline="WRONG ANSWERS ONLY",
            )
        campaigns["fandom_caption_paladin"] = {
            "campaign_id": "fandom_caption_paladin",
            "kind": "fandom",
            "title": "Caption This: Sparkling Undead Paladin",
            "text": "Caption this WoW Classic face. Wrong answers only.",
            "reply_text": "",
            "image_paths": [str(cap_paladin_path)],
        }

    grid_path = render_cast_crime_grid_card(root, camp_root / "fandom_cast_grid" / "cast_dungeon_crimes.png")
    campaigns["fandom_cast_grid"] = {
        "campaign_id": "fandom_cast_grid",
        "kind": "fandom",
        "title": "9-Class Dungeon Archetypes Grid",
        "text": "Tag your WoW Classic main. Which dungeon crime are you guilty of?",
        "reply_text": "",
        "image_paths": [str(grid_path)],
    }

    # Write campaign manifest + quick copy-paste playbook markdown
    summary = {
        "reply_memes": reply_manifest,
        "campaigns": campaigns,
    }
    (camp_root / "campaigns.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    md_lines = [
        "# SlopWowToon (`@slopwowtoon`) X Social Playbook",
        "",
        "## Pillar 6 (MAIN): Image-Only Viral Replies (0 Text · 0 Watermark)",
        "",
        "- **Rule**: When replying under `@Warcraft`, `@Wowhead`, or viral WoW Classic clips, leave the reply text **100% EMPTY (`\"\"`)** and attach **1 PNG** from `data/x_kit/reply_memes/`.",
        "- Visual cheat sheet: `data/x_kit/reply_memes/CONTACT_SHEET.png` (28 ready-to-throw memes).",
        "- Instant custom reply meme CLI:",
        "  ```powershell",
        '  python -m wow_sloptoon.cli x-social reply-meme --base who_pulled --caption "AVERAGE\\nPUG RUN" --accent purple',
        "  ```",
        "",
        "## Pillar 1 & 5: Ready-to-Post Campaigns (Link-in-Reply, 0 Watermark)",
        "",
    ]
    for cid, c in campaigns.items():
        md_lines.append(f"### `{cid}` — {c['title']} (`{c['kind']}`)")
        md_lines.append("```text")
        md_lines.append(c["text"])
        md_lines.append("```")
        if c["reply_text"]:
            md_lines.append("Self-reply (`Link-in-Reply`):")
            md_lines.append("```text")
            md_lines.append(c["reply_text"])
            md_lines.append("```")
        md_lines.append("Images:")
        for img in c["image_paths"]:
            md_lines.append(f"- `{img}`")
        md_lines.append("")

    (root / "data" / "x_kit" / "X_SOCIAL_PLAYBOOK.md").write_text(
        "\n".join(md_lines),
        encoding="utf-8",
    )
    return summary
