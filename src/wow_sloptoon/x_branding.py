"""Studio-grade X (Twitter) branding kit & multi-image post pack generator for SlopWowToon.

Generates pixel-exact social assets directly from canonical 2.5-head SD artworks (zero API cost):
- `profile_avatar_800x800.png` (Undead Paladin + Voidwalker mascot on sky-blue pop badge)
- `profile_avatar_alt_mage_800x800.png` (Skyborne Mage alternative mascot badge)
- `header_banner_1500x500.png` (X 1500x500 header respecting bottom-left avatar safe zone)
- `og_card_1200x630.png` (1200x630 OpenGraph / X Summary Large Image share card)
- `data/x_kit/` local upload-ready 4-image X comic post packs & setup guide
"""

from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from wow_sloptoon.composer import (
    INK_BLACK,
    MUTED_INK,
    PURE_WHITE,
    WATERMARK_ACCENT_BLUE,
    WATERMARK_LINK_BLUE,
    clean_white_bg,
    draw_minimal_pill,
    load_font,
)
from wow_sloptoon.en_edition import EnEpisodeRecord, X_HANDLE
from wow_sloptoon.ref_composer import _crop_front_view


def _extract_rgba_subject(
    im: Image.Image,
    *,
    white_thresh: int = 242,
    sticker_outline_px: int = 0,
) -> Image.Image:
    """Remove only exterior pure-white background while keeping interior white clothing/eyes opaque."""
    from scipy import ndimage

    rgb = clean_white_bg(im.convert("RGB"))
    arr = np.asarray(rgb)
    h, w, _ = arr.shape

    # Identify exterior background connected to the 4 outer edges
    is_white = np.all(arr >= white_thresh, axis=2)
    padded = np.pad(is_white, 1, constant_values=True)
    labels, _ = ndimage.label(padded)
    ext_bg = (labels == labels[0, 0])[1:-1, 1:-1]

    # Soft 1px feather along exterior boundary for smooth compositing
    fg = ~ext_bg
    alpha = np.where(fg, 255, 0).astype(np.uint8)
    rgba_arr = np.dstack([arr, alpha])
    rgba = Image.fromarray(rgba_arr, mode="RGBA")

    # Tight crop to foreground bounding box
    bbox = rgba.getbbox()
    if bbox:
        rgba = rgba.crop(bbox)

    if sticker_outline_px > 0:
        pad = sticker_outline_px + 4
        nw, nh = rgba.width + pad * 2, rgba.height + pad * 2
        expanded = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
        expanded.paste(rgba, (pad, pad))

        # Build crisp white die-cut halo + soft subtle drop shadow
        alpha_ch = expanded.getchannel("A")
        k = sticker_outline_px * 2 + 1
        halo_alpha = alpha_ch.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.GaussianBlur(0.8))
        white_halo = Image.new("RGBA", (nw, nh), (255, 255, 255, 255))
        white_halo.putalpha(halo_alpha)

        shadow_alpha = halo_alpha.filter(ImageFilter.GaussianBlur(4.0))
        shadow_arr = np.asarray(shadow_alpha, dtype=np.float32) * 0.16
        shadow = Image.new("RGBA", (nw, nh), (15, 23, 42, 255))
        shadow.putalpha(Image.fromarray(shadow_arr.astype(np.uint8), mode="L"))

        out = Image.new("RGBA", (nw + 6, nh + 8), (0, 0, 0, 0))
        out.alpha_composite(shadow, dest=(3, 6))
        out.alpha_composite(white_halo, dest=(0, 0))
        out.alpha_composite(expanded, dest=(0, 0))
        return out

    return rgba


def _draw_4pt_sparkle(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r_outer: float,
    r_inner: float,
    fill: tuple[int, int, int, int],
) -> None:
    pts: list[tuple[float, float]] = []
    for i in range(8):
        ang = i * (math.pi / 4.0)
        r = r_outer if i % 2 == 0 else r_inner
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    draw.polygon(pts, fill=fill)


def _make_sky_radial_bg(size: tuple[int, int]) -> Image.Image:
    """Create a vibrant pastel sky-blue comic pop radial gradient background."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - w * 0.5) / (w * 0.55)
    ny = (yy - h * 0.48) / (h * 0.55)
    dist = np.clip(np.sqrt(nx * nx + ny * ny), 0.0, 1.0)

    c_in = np.array([242.0, 250.0, 255.0], dtype=np.float32)   # #F2FAFF crisp center
    c_mid = np.array([186.0, 230.0, 253.0], dtype=np.float32)  # #BAE6FD sky pastel
    c_out = np.array([56.0, 189.0, 248.0], dtype=np.float32)   # #38BDF8 vibrant rim

    t1 = np.clip(dist / 0.62, 0.0, 1.0)[:, :, None]
    t2 = np.clip((dist - 0.62) / 0.38, 0.0, 1.0)[:, :, None]
    rgb = c_in * (1.0 - t1) + c_mid * t1
    rgb = np.where(dist[:, :, None] > 0.62, c_mid * (1.0 - t2) + c_out * t2, rgb)
    bg = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")

    # Add crisp subtle white halftone comic dots in outer ring
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    step = 28
    for gy in range(step // 2, h, step):
        for gx in range(step // 2, w, step):
            dx = (gx - w * 0.5) / (w * 0.5)
            dy = (gy - h * 0.5) / (h * 0.5)
            r = math.hypot(dx, dy)
            if 0.52 <= r <= 1.15:
                rad = 2.0 + (r - 0.52) * 5.2
                od.ellipse(
                    [gx - rad, gy - rad, gx + rad, gy + rad],
                    fill=(255, 255, 255, 72),
                )
    bg.alpha_composite(overlay)
    return bg


def _draw_brand_wordmark(
    canvas: Image.Image,
    x: int,
    y: int,
    font_size: int = 86,
) -> tuple[int, int]:
    """Draw razor-sharp 2-tone `SLOP` + `WOW` + `TOON` comic wordmark. Returns `(total_w, total_h)`."""
    d = ImageDraw.Draw(canvas)
    f = load_font(font_size, weight="Black")
    parts = [
        ("SLOP", INK_BLACK),
        ("WOW", WATERMARK_LINK_BLUE),
        ("TOON", INK_BLACK),
    ]
    full_str = "".join(p[0] for p in parts)
    bb = d.textbbox((0, 0), full_str, font=f)
    total_h = int(bb[3] - bb[1])

    cur_x = float(x)
    base_y = y - bb[1]
    for txt, col in parts:
        # Subtle crisp comic shadow
        d.text((round(cur_x) + 3, round(base_y) + 4), txt, font=f, fill=(203, 213, 225))
        d.text((round(cur_x), round(base_y)), txt, font=f, fill=col)
        cur_x += float(d.textlength(txt, font=f))
    return int(round(cur_x - x)), total_h


def _fit_rgba_to_height(im: Image.Image, target_h: int) -> Image.Image:
    scale = target_h / max(1, im.height)
    nw = max(1, int(round(im.width * scale)))
    return im.resize((nw, target_h), Image.Resampling.LANCZOS)


def generate_x_profile_avatars(
    assets_dir: Path,
    clean_cuts_dir: Path,
    out_dir: Path,
) -> tuple[Path, Path]:
    """Generate two crisp 800x800 circular-safe X profile avatars (Primary & Alt)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    size = 800

    # --- Avatar 1 (Primary): Sparkling Undead Paladin (closed ink outline) + Peeking Voidwalker ---
    bg1 = _make_sky_radial_bg((size, size))
    pala_cut = clean_cuts_dir / "ep113" / "cut_04.png"
    pala_fallback = assets_dir / "turnarounds" / "undead_paladin.jpg"
    vw_src = assets_dir / "turnarounds" / "warlock_voidwalker.jpg"

    if pala_cut.exists():
        with Image.open(pala_cut) as raw_pala:
            pala_rgba = _extract_rgba_subject(raw_pala, white_thresh=244, sticker_outline_px=6)
    else:
        with Image.open(pala_fallback) as raw_pala:
            pala_rgba = _extract_rgba_subject(_crop_front_view(raw_pala), white_thresh=244, sticker_outline_px=6)

    pala_fit = _fit_rgba_to_height(pala_rgba, 635)
    px = (size - pala_fit.width) // 2 - 22
    py = (size - pala_fit.height) // 2 + 22
    bg1.alpha_composite(pala_fit, dest=(px, py))

    if vw_src.exists():
        with Image.open(vw_src) as raw_vw:
            vw_front = _crop_front_view(raw_vw)
        vw_rgba = _extract_rgba_subject(vw_front, white_thresh=242, sticker_outline_px=6)
        vw_fit = _fit_rgba_to_height(vw_rgba, 230)
        bg1.alpha_composite(vw_fit, dest=(size - vw_fit.width - 96, size - vw_fit.height - 110))

    # Crisp comic sparkle pops inside circular safe zone
    sp = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sp)
    _draw_4pt_sparkle(sd, 152, 224, 24, 7, (255, 255, 255, 245))
    _draw_4pt_sparkle(sd, 646, 210, 22, 6, (250, 204, 21, 245))
    _draw_4pt_sparkle(sd, 146, 540, 16, 5, (250, 204, 21, 230))
    bg1.alpha_composite(sp)

    primary_path = out_dir / "profile_avatar_800x800.png"
    bg1.convert("RGB").save(primary_path, format="PNG", optimize=True)

    # --- Avatar 2 (Alternative): Cheerful Skyborne Mage + Baby Bear ---
    bg2 = _make_sky_radial_bg((size, size))
    mage_cut = clean_cuts_dir / "ep114" / "cut_01.png"
    mage_fallback = assets_dir / "turnarounds" / "skyborne_mage.jpg"
    bear_src = assets_dir / "turnarounds" / "hunter_bear.jpg"

    if mage_cut.exists():
        with Image.open(mage_cut) as raw_m:
            mw, mh = raw_m.size
            crop_m = raw_m.crop((0, 0, mw, int(mh * 0.78)))
            mage_rgba = _extract_rgba_subject(crop_m, white_thresh=242, sticker_outline_px=6)
    else:
        with Image.open(mage_fallback) as raw_m:
            mage_rgba = _extract_rgba_subject(_crop_front_view(raw_m), white_thresh=242, sticker_outline_px=6)

    mage_fit = _fit_rgba_to_height(mage_rgba, 630)
    bg2.alpha_composite(mage_fit, dest=((size - mage_fit.width) // 2 - 42, size - mage_fit.height + 16))

    if bear_src.exists():
        with Image.open(bear_src) as raw_b:
            b_front = _crop_front_view(raw_b)
        b_rgba = _extract_rgba_subject(b_front, white_thresh=242, sticker_outline_px=6)
        b_fit = _fit_rgba_to_height(b_rgba, 225)
        bg2.alpha_composite(b_fit, dest=(size - b_fit.width - 102, size - b_fit.height - 112))

    sp2 = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sd2 = ImageDraw.Draw(sp2)
    _draw_4pt_sparkle(sd2, 160, 210, 22, 6, (255, 255, 255, 245))
    _draw_4pt_sparkle(sd2, 650, 216, 24, 7, (250, 204, 21, 245))
    bg2.alpha_composite(sp2)

    alt_path = out_dir / "profile_avatar_alt_mage_800x800.png"
    bg2.convert("RGB").save(alt_path, format="PNG", optimize=True)
    return primary_path, alt_path


def _compose_brand_banner(
    width: int,
    height: int,
    assets_dir: Path,
    clean_cuts_dir: Path,
    *,
    is_x_header: bool,
) -> Image.Image:
    """Render either the 1500x500 X header banner or 1200x630 OG card with crisp chibi squad art."""
    canvas = Image.new("RGBA", (width, height), (*PURE_WHITE, 255))
    d = ImageDraw.Draw(canvas)

    # Right diagonal pastel sky-blue comic showcase panel
    split_top = int(width * (0.48 if is_x_header else 0.52))
    split_bot = int(width * (0.43 if is_x_header else 0.46))
    d.polygon(
        [(split_top, 0), (width, 0), (width, height), (split_bot, height)],
        fill=(224, 242, 254, 255),  # #E0F2FE
    )
    # Secondary brighter diagonal stripe
    d.polygon(
        [(split_top + 90, 0), (width, 0), (width, height), (split_bot + 90, height)],
        fill=(240, 249, 255, 255),  # #F0F9FF
    )
    # Subtle comic dots inside right pastel zone
    dot_step = 30
    for gy in range(18, height, dot_step):
        for gx in range(split_top + 30, width, dot_step):
            d.ellipse([gx - 2, gy - 2, gx + 2, gy + 2], fill=(125, 211, 252, 95))

    # Crisp diagonal dark comic panel border + sky accent stripe
    d.line([(split_top, 0), (split_bot, height)], fill=(*INK_BLACK, 255), width=5)
    d.line([(split_top - 10, 0), (split_bot - 10, height)], fill=(*WATERMARK_ACCENT_BLUE, 255), width=4)

    # Assemble canonical chibi squad on the right showcase half (zero floor tiles!)
    turnarounds = assets_dir / "turnarounds"

    def _load_turnaround_rgba(filename: str, outline: int = 6) -> Image.Image | None:
        p = turnarounds / filename
        if not p.exists():
            return None
        with Image.open(p) as raw:
            front = _crop_front_view(raw)
        return _extract_rgba_subject(front, white_thresh=240, sticker_outline_px=outline)

    mage_im = _load_turnaround_rgba("skyborne_mage.jpg", outline=6)
    orc_im = _load_turnaround_rgba("orc_warrior.jpg", outline=6)
    rogue_im = _load_turnaround_rgba("gnome_rogue.jpg", outline=6)
    lock_im = _load_turnaround_rgba("human_warlock.jpg", outline=6)
    pala_im = _load_turnaround_rgba("undead_paladin.jpg", outline=6)
    vw_im = _load_turnaround_rgba("warlock_voidwalker.jpg", outline=5)
    bear_im = _load_turnaround_rgba("hunter_bear.jpg", outline=5)

    if is_x_header:
        # 1500x500 clean 5-hero + 2-pet squad across x=715..1485 with zero overlap clipping
        if orc_im is not None:
            o_fit = _fit_rgba_to_height(orc_im, 415)
            canvas.alpha_composite(o_fit, dest=(710, 82))
        if pala_im is not None:
            p_fit = _fit_rgba_to_height(pala_im, 410)
            canvas.alpha_composite(p_fit, dest=(1055, 86))
        if rogue_im is not None:
            r_fit = _fit_rgba_to_height(rogue_im, 405)
            canvas.alpha_composite(r_fit, dest=(1235, 92))
        if mage_im is not None:
            m_fit = _fit_rgba_to_height(mage_im, 465)
            canvas.alpha_composite(m_fit, dest=(865, 34))
        if vw_im is not None:
            v_fit = _fit_rgba_to_height(vw_im, 146)
            canvas.alpha_composite(v_fit, dest=(722, 18))
        if bear_im is not None:
            b_fit = _fit_rgba_to_height(bear_im, 185)
            canvas.alpha_composite(b_fit, dest=(1140, 308))
    else:
        # 1200x630 OpenGraph / X Summary Large Image card
        if orc_im is not None:
            o_fit = _fit_rgba_to_height(orc_im, 425)
            canvas.alpha_composite(o_fit, dest=(592, 188))
        if lock_im is not None:
            l_fit = _fit_rgba_to_height(lock_im, 430)
            canvas.alpha_composite(l_fit, dest=(935, 186))
        if mage_im is not None:
            m_fit = _fit_rgba_to_height(mage_im, 505)
            canvas.alpha_composite(m_fit, dest=(745, 110))
        if vw_im is not None:
            v_fit = _fit_rgba_to_height(vw_im, 170)
            canvas.alpha_composite(v_fit, dest=(998, 38))
        if bear_im is not None:
            b_fit = _fit_rgba_to_height(bear_im, 185)
            canvas.alpha_composite(b_fit, dest=(635, 430))

    # Sparkle accents on right panel
    sp_d = ImageDraw.Draw(canvas)
    _draw_4pt_sparkle(sp_d, width - 56, 56, 20, 6, (250, 204, 21, 245))
    if not is_x_header:
        _draw_4pt_sparkle(sp_d, split_top + 62, 62, 18, 5, (14, 165, 233, 220))
    else:
        _draw_4pt_sparkle(sp_d, split_top + 165, 44, 15, 4, (14, 165, 233, 220))

    # Left typography zone (keep bottom-left x:0..310, y:320..500 CLEAR on X header!)
    rgb_canvas = canvas.convert("RGB")
    if is_x_header:
        left_x = 64
        draw_minimal_pill(
            rgb_canvas,
            cx=left_x + 190,
            cy=86,
            text="ORIGINAL AZEROTH CHIBI COMICS",
            bg_col=INK_BLACK,
            txt_col=PURE_WHITE,
            dot_col=WATERMARK_ACCENT_BLUE,
            font_size=15,
            pad_xy=(18, 8),
        )
        # Bold 2-tone logo strictly inside white left zone with generous margin before divider
        _draw_brand_wordmark(rgb_canvas, left_x, 134, font_size=68)

        td = ImageDraw.Draw(rgb_canvas)
        f_tag = load_font(22, weight="Bold")
        td.text((left_x + 2, 232), "6-Panel Fantasy MMO Comedy Strips", font=f_tag, fill=INK_BLACK)
        f_sub = load_font(17, weight="Medium")
        td.text(
            (left_x + 2, 268),
            "Dungeon wipes · Buff macros · Pure chaos, zero filler",
            font=f_sub,
            fill=MUTED_INK,
        )

        # Bottom CTA pills shifted right (x >= 325) so X's bottom-left avatar NEVER covers them!
        draw_minimal_pill(
            rgb_canvas,
            cx=418,
            cy=370,
            text=X_HANDLE,
            bg_col=INK_BLACK,
            txt_col=PURE_WHITE,
            dot_col=WATERMARK_ACCENT_BLUE,
            font_size=18,
            pad_xy=(18, 9),
        )
        draw_minimal_pill(
            rgb_canvas,
            cx=448,
            cy=432,
            text="slopwow.github.io/en",
            bg_col=PURE_WHITE,
            txt_col=WATERMARK_LINK_BLUE,
            border_col=WATERMARK_ACCENT_BLUE,
            font_size=18,
            pad_xy=(20, 8),
        )
    else:
        left_x = 54
        draw_minimal_pill(
            rgb_canvas,
            cx=left_x + 188,
            cy=118,
            text="ORIGINAL AZEROTH CHIBI COMICS",
            bg_col=INK_BLACK,
            txt_col=PURE_WHITE,
            dot_col=WATERMARK_ACCENT_BLUE,
            font_size=15,
            pad_xy=(18, 8),
        )
        _draw_brand_wordmark(rgb_canvas, left_x, 174, font_size=60)

        td = ImageDraw.Draw(rgb_canvas)
        f_tag = load_font(23, weight="Bold")
        td.text((left_x + 2, 274), "Short 6-Panel MMO Comedy Strips", font=f_tag, fill=INK_BLACK)
        f_sub = load_font(18, weight="Medium")
        td.text((left_x + 2, 318), "9 original chibi heroes + 2 tiny companions", font=f_sub, fill=MUTED_INK)
        td.text((left_x + 2, 348), "Pure white panels, instant punchlines.", font=f_sub, fill=MUTED_INK)

        draw_minimal_pill(
            rgb_canvas,
            cx=left_x + 115,
            cy=465,
            text=X_HANDLE,
            bg_col=INK_BLACK,
            txt_col=PURE_WHITE,
            dot_col=WATERMARK_ACCENT_BLUE,
            font_size=20,
            pad_xy=(20, 10),
        )
        draw_minimal_pill(
            rgb_canvas,
            cx=left_x + 165,
            cy=535,
            text="slopwow.github.io/en",
            bg_col=PURE_WHITE,
            txt_col=WATERMARK_LINK_BLUE,
            border_col=WATERMARK_ACCENT_BLUE,
            font_size=20,
            pad_xy=(22, 9),
        )

    return rgb_canvas


def generate_x_header_and_og(
    assets_dir: Path,
    clean_cuts_dir: Path,
    out_dir: Path,
) -> tuple[Path, Path]:
    """Generate exact 1500x500 X header banner and 1200x630 OpenGraph card."""
    out_dir.mkdir(parents=True, exist_ok=True)
    header_im = _compose_brand_banner(1500, 500, assets_dir, clean_cuts_dir, is_x_header=True)
    header_path = out_dir / "header_banner_1500x500.png"
    header_im.save(header_path, format="PNG", optimize=True)

    og_im = _compose_brand_banner(1200, 630, assets_dir, clean_cuts_dir, is_x_header=False)
    og_path = out_dir / "og_card_1200x630.png"
    og_im.save(og_path, format="PNG", optimize=True)
    return header_path, og_path


def render_x_end_cta_card(
    ep: EnEpisodeRecord,
    avatar_path: Path,
    out_path: Path,
) -> Path:
    """Render a crisp 900x1320 4th swipe card for X multi-image comic posts."""
    w, h = 900, 1320
    canvas = Image.new("RGB", (w, h), PURE_WHITE)
    d = ImageDraw.Draw(canvas)
    cx = w / 2.0

    # Clean rounded card frame matching SlopWowToon visual identity
    d.rounded_rectangle([42, 42, w - 42, h - 42], radius=36, fill=(248, 252, 255), outline=INK_BLACK, width=4)

    draw_minimal_pill(
        canvas,
        cx=cx,
        cy=155,
        text=f"END OF EP.{ep.episode_number}  ·  THANKS FOR READING!",
        bg_col=INK_BLACK,
        txt_col=PURE_WHITE,
        dot_col=WATERMARK_ACCENT_BLUE,
        font_size=18,
        pad_xy=(22, 10),
    )

    if avatar_path.exists():
        with Image.open(avatar_path) as av:
            av_sz = 340
            av_res = av.convert("RGBA").resize((av_sz, av_sz), Image.Resampling.LANCZOS)
            mask = Image.new("L", (av_sz, av_sz), 0)
            ImageDraw.Draw(mask).ellipse([0, 0, av_sz - 1, av_sz - 1], fill=255)
            # Draw crisp circular ink border
            ax = int(cx - av_sz / 2)
            ay = 250
            d.ellipse([ax - 6, ay - 6, ax + av_sz + 6, ay + av_sz + 6], fill=INK_BLACK)
            canvas.paste(av_res.convert("RGB"), (ax, ay), mask=mask)

    # Wordmark centered
    f_logo = load_font(78, weight="Black")
    parts = [("SLOP", INK_BLACK), ("WOW", WATERMARK_LINK_BLUE), ("TOON", INK_BLACK)]
    total_w = sum(float(d.textlength(t, font=f_logo)) for t, _ in parts)
    cur_x = cx - total_w / 2.0
    for txt, col in parts:
        d.text((round(cur_x), 650), txt, font=f_logo, fill=col)
        cur_x += float(d.textlength(txt, font=f_logo))

    f_h2 = load_font(30, weight="Bold")
    line1 = "Liked this strip? Follow for more!"
    w1 = float(d.textlength(line1, font=f_h2))
    d.text((round(cx - w1 / 2), 770), line1, font=f_h2, fill=INK_BLACK)

    f_sub = load_font(22, weight="Medium")
    line2 = "Original 6-panel Azeroth chibi comedy strips"
    w2 = float(d.textlength(line2, font=f_sub))
    d.text((round(cx - w2 / 2), 826), line2, font=f_sub, fill=MUTED_INK)

    draw_minimal_pill(
        canvas,
        cx=cx,
        cy=950,
        text=f"Follow {X_HANDLE} on X",
        bg_col=INK_BLACK,
        txt_col=PURE_WHITE,
        dot_col=WATERMARK_ACCENT_BLUE,
        font_size=28,
        pad_xy=(34, 16),
    )

    draw_minimal_pill(
        canvas,
        cx=cx,
        cy=1065,
        text="READ ALL STRIPS  >>  slopwow.github.io/en",
        bg_col=PURE_WHITE,
        txt_col=WATERMARK_LINK_BLUE,
        border_col=WATERMARK_ACCENT_BLUE,
        font_size=24,
        pad_xy=(30, 14),
    )

    f_foot = load_font(18, weight="Medium")
    foot_txt = "Repost & bookmark to share with your guildies!"
    wf = float(d.textlength(foot_txt, font=f_foot))
    d.text((round(cx - wf / 2), 1165), foot_txt, font=f_foot, fill=MUTED_INK)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)
    return out_path


def build_x_launch_kit(
    en_records: Sequence[EnEpisodeRecord],
    *,
    project_root: Path,
    branding_dir: Path,
    x_kit_dir: Path,
) -> Path:
    """Export local X upload-ready 4-image post packs and copy-paste launch guide into `data/x_kit/`."""
    x_kit_dir.mkdir(parents=True, exist_ok=True)
    avatar_path = branding_dir / "profile_avatar_800x800.png"
    posts_root = x_kit_dir / "posts"
    posts_root.mkdir(parents=True, exist_ok=True)

    guide_lines = [
        "# SlopWowToon (`@slopwowtoon`) X (Twitter) Launch & Upload Kit",
        "",
        "## 1. X Account Setup (1-Minute Copy-Paste)",
        "",
        "| Field | Recommended Value |",
        "| :--- | :--- |",
        "| **Handle (Username)** | `@slopwowtoon` (Backup: `@slopwowtoons`, `@slopwow_comics`) |",
        "| **Display Name** | `SlopWowToon` |",
        "| **Bio (146 chars)** | `Original 6-panel Azeroth chibi comedy strips. Dungeon wipes, buff macros, sketchy rogues & zero-chill tanks. Read all strips: slopwow.github.io/en` |",
        "| **Location** | `Azeroth` |",
        "| **Website** | `https://slopwow.github.io/en/` |",
        "| **Profile Photo (800×800)** | `assets/x_branding/profile_avatar_800x800.png` (Alt: `profile_avatar_alt_mage_800x800.png`) |",
        "| **Header Banner (1500×500)** | `assets/x_branding/header_banner_1500x500.png` |",
        "",
        "## 2. Pinned Intro Post (Pin right after creating account)",
        "",
        "```text",
        "Welcome to SlopWowToon!",
        "",
        "Original 6-panel chibi comedy strips about classic Azeroth dungeon chaos, sketchy rogues, zero-chill tanks, and tired healers.",
        "",
        "Read the full archive (free, pure white, mobile-friendly):",
        "https://slopwow.github.io/en/",
        "",
        "#WorldOfWarcraft #WoWClassic #WoWForever #Webcomic #MMORPG",
        "```",
        "",
        "*(Attach `assets/x_branding/og_card_1200x630.png` or `data/x_kit/posts/en001/1_page_1.png`~`4_follow_cta.png`)*",
        "",
        "## 3. Ready-to-Post Episode Packs (4-Image Swipeable X Posts)",
        "",
        "Attach all 4 PNGs in each folder in numeric order (`1_page_1.png` -> `4_follow_cta.png`).",
        "",
    ]

    for ep in sorted(en_records, key=lambda r: r.episode_number):
        ep_pack_dir = posts_root / ep.episode_id
        ep_pack_dir.mkdir(parents=True, exist_ok=True)
        for idx, p_rel in enumerate(ep.page_images_rel[:3], start=1):
            src = project_root / p_rel
            if src.exists():
                shutil.copy2(src, ep_pack_dir / f"{idx}_page_{idx}.png")
        render_x_end_cta_card(ep, avatar_path, ep_pack_dir / "4_follow_cta.png")

        hook = ep.x_hook or f"EP.{ep.episode_number}: {ep.title}"
        ep_url = f"https://slopwow.github.io/en/episodes/{ep.episode_id}.html"
        guide_lines.extend([
            f"### EP.{ep.episode_number} — {ep.title} (`data/x_kit/posts/{ep.episode_id}/`)",
            "```text",
            hook,
            "",
            f"Full strip & archive: {ep_url}",
            "#WorldOfWarcraft #WoWClassic #WoWForever #WoWArt #Webcomic",
            "```",
            "",
        ])

    guide_path = x_kit_dir / "X_SETUP_AND_POSTS.md"
    guide_path.write_text("\n".join(guide_lines), encoding="utf-8")
    return guide_path
