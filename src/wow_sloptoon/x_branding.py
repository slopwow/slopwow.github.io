"""Editorial manga-panel X (Twitter) branding kit & multi-image post pack generator for SlopWowToon.

Follows anti-slop editorial design discipline (tasteskill 2.5):
- Pure `#FFFFFF` manga paper + `#141414` crisp ink panel frames (zero cyan polka-dots, zero cheap gradients)
- Showcases actual iconic high-expression comic cuts already in the archive (`style_master_ep077.jpg`,
  `style_master_ep025.jpg`, `ep033` OOM Mage behind water flasks, `ep045` panicked Warlock + Voidwalker)
  instead of stiff A-poses
- Clean monochrome editorial typography with safe spacing around X's bottom-left circular avatar crop
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

from wow_sloptoon.composer import (
    INK_BLACK,
    PURE_WHITE,
    clean_white_bg,
    draw_4x_rect_border,
    extract_art_bbox,
    load_font,
)
from wow_sloptoon.en_edition import EnEpisodeRecord, X_HANDLE

EDITORIAL_INK: tuple[int, int, int] = (20, 20, 20)        # #141414 manga ink
EDITORIAL_MUTED: tuple[int, int, int] = (92, 95, 102)     # #5C5F66 stone neutral
EDITORIAL_SURFACE: tuple[int, int, int] = (245, 245, 243) # #F5F5F3 warm paper step
EDITORIAL_BLUE: tuple[int, int, int] = (26, 75, 224)      # #1A4BE0 Sheet & Biro accent


def _load_editorial_font(size: int, *, style: str = "bold") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a crisp geometric/neo-grotesk Latin font (prefers Segoe UI / Bahnschrift / Arial / DejaVu)."""
    s = style.lower()
    if s == "mono":
        paths = [
            "C:/Windows/Fonts/consola.ttf",
            "C:/Windows/Fonts/lucon.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
    elif s == "black":
        paths = [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/NotoSansKR-VF.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    elif s == "bold":
        paths = [
            "C:/Windows/Fonts/seguisb.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    else:
        paths = [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]

    for p in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, max(10, int(size)))
            except Exception:
                continue
    return load_font(size, weight="Black" if s in ("black", "bold") else "Medium")


def _crop_art_tight(im: Image.Image, pad_ratio: float = 0.03) -> Image.Image:
    """Clean white background and tight-crop around non-white artwork."""
    cleaned = clean_white_bg(im.convert("RGB"))
    bb = extract_art_bbox(cleaned, threshold=252)
    if bb is None:
        return cleaned
    x0, y0, x1, y1 = bb
    w, h = x1 - x0 + 1, y1 - y0 + 1
    px = max(2, int(round(w * pad_ratio)))
    py = max(2, int(round(h * pad_ratio)))
    return cleaned.crop((
        max(0, x0 - px),
        max(0, y0 - py),
        min(cleaned.width, x1 + px + 1),
        min(cleaned.height, y1 + py + 1),
    ))


def _place_cut_in_panel(
    canvas: Image.Image,
    rect: tuple[int, int, int, int],
    img_path: Path,
    *,
    mode: str = "contain",
    pad_px: int = 12,
    bottom_anchor: bool = False,
    border_px: float = 3.0,
) -> None:
    """Render an existing comic cut cleanly inside a crisp `#141414` manga panel frame."""
    x0, y0, x1, y1 = rect
    pw, ph = x1 - x0, y1 - y0
    panel = Image.new("RGB", (pw, ph), PURE_WHITE)

    if img_path.exists():
        with Image.open(img_path) as raw:
            art = _crop_art_tight(raw, pad_ratio=0.02 if mode == "contain" else 0.0)

        if mode == "cover_fill":
            # Fill square/near-square reaction panels cleanly by height (up to slight horizontal trim
            # of outer margin lines) so bust close-ups never leave awkward empty space at the top.
            target_h = max(16, ph - pad_px)
            scale = target_h / max(1, art.height)
            # Cap slight overflow at 1.06x panel width so main character + pet stay cleanly framed
            if art.width * scale > pw * 1.06:
                scale = (pw * 1.06) / max(1, art.width)
            nw = max(1, int(round(art.width * scale)))
            nh = max(1, int(round(art.height * scale)))
            resized = clean_white_bg(art.resize((nw, nh), Image.Resampling.LANCZOS))
            if nw > pw:
                left = (nw - pw) // 2
                resized = resized.crop((left, 0, left + pw, nh))
                nw = pw
            px = (pw - nw) // 2
            py = (ph - nh) if bottom_anchor else (ph - nh) // 2
            panel.paste(resized, (px, py))
        elif mode == "cover_bust":
            # Fill panel height edge-to-edge for bust cuts (matches native manga close-up framing)
            scale = ph / max(1, art.height)
            if art.width * scale > pw - 8:
                scale = (pw - 8) / max(1, art.width)
            nw = max(1, int(round(art.width * scale)))
            nh = max(1, int(round(art.height * scale)))
            resized = clean_white_bg(art.resize((nw, nh), Image.Resampling.LANCZOS))
            px = (pw - nw) // 2
            py = (ph - nh) if bottom_anchor else (ph - nh) // 2
            panel.paste(resized, (px, py))
        else:
            avail_w = max(16, pw - pad_px * 2)
            avail_h = max(16, ph - pad_px * 2)
            scale = min(avail_w / max(1, art.width), avail_h / max(1, art.height))
            nw = max(1, int(round(art.width * scale)))
            nh = max(1, int(round(art.height * scale)))
            resized = clean_white_bg(art.resize((nw, nh), Image.Resampling.LANCZOS))
            px = (pw - nw) // 2
            py = (ph - nh - pad_px // 2) if bottom_anchor else (ph - nh) // 2
            panel.paste(resized, (px, py))

    canvas.paste(panel, (x0, y0))
    if border_px > 0:
        draw_4x_rect_border(canvas, rect, stroke_px=border_px, color=EDITORIAL_INK)


def _draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int],
    tracking: float = 0.0,
) -> float:
    """Draw text with exact pixel letter-spacing (supports tight negative editorial tracking)."""
    x, y = xy
    cur_x = float(x)
    for idx, ch in enumerate(text):
        draw.text((round(cur_x), round(y)), ch, font=font, fill=fill)
        adv = float(draw.textlength(ch, font=font))
        cur_x += adv + (tracking if idx < len(text) - 1 else 0.0)
    return cur_x - x


def generate_x_profile_avatars(
    assets_dir: Path,
    clean_cuts_dir: Path,
    out_dir: Path,
) -> tuple[Path, Path]:
    """Generate clean pure-white manga artist X profile avatars (`800x800`) from iconic existing cuts.

    - Primary (`profile_avatar_800x800.png`): `assets/style_master_ep077.jpg` (sparkling Undead Paladin)
    - Alt (`profile_avatar_alt_dice_800x800.png`): `assets/style_master_ep025.jpg` (golden loot dice Tauren Druid)
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    size = 800

    # --- Primary Avatar: Pure white crisp full-bleed close-up of `style_master_ep077.jpg` ---
    av1 = Image.new("RGB", (size, size), PURE_WHITE)
    ep077_path = assets_dir / "style_master_ep077.jpg"
    if ep077_path.exists():
        with Image.open(ep077_path) as raw:
            art = _crop_art_tight(raw, pad_ratio=0.0)
        # Fit full height (`800px`) edge-to-edge so top skull edge & bottom cape never float mid-frame
        scale = size / max(1, art.height)
        nw = max(1, int(round(art.width * scale)))
        nh = size
        res = clean_white_bg(art.resize((nw, nh), Image.Resampling.LANCZOS))
        if nw > size:
            left = (nw - size) // 2
            res = res.crop((left, 0, left + size, size))
            av1.paste(res, (0, 0))
        else:
            av1.paste(res, ((size - nw) // 2, 0))
    primary_path = out_dir / "profile_avatar_800x800.png"
    av1.save(primary_path, format="PNG", optimize=True)

    # --- Alt Avatar: Pure white crisp `style_master_ep025.jpg` (Golden Dice Tauren Druid) ---
    av2 = Image.new("RGB", (size, size), PURE_WHITE)
    ep025_path = assets_dir / "style_master_ep025.jpg"
    if ep025_path.exists():
        with Image.open(ep025_path) as raw:
            art = _crop_art_tight(raw, pad_ratio=0.02)
        scale = min((size - 120) / max(1, art.width), (size - 120) / max(1, art.height))
        nw = max(1, int(round(art.width * scale)))
        nh = max(1, int(round(art.height * scale)))
        res = clean_white_bg(art.resize((nw, nh), Image.Resampling.LANCZOS))
        av2.paste(res, ((size - nw) // 2, (size - nh) // 2 + 8))
    alt_path = out_dir / "profile_avatar_alt_dice_800x800.png"
    av2.save(alt_path, format="PNG", optimize=True)

    # Remove legacy alt filename if present
    (out_dir / "profile_avatar_alt_mage_800x800.png").unlink(missing_ok=True)

    return primary_path, alt_path


def generate_x_header_and_og(
    assets_dir: Path,
    clean_cuts_dir: Path,
    out_dir: Path,
) -> tuple[Path, Path]:
    """Generate Swiss-editorial manga-spread X header (`1500x500`) and OG share card (`1200x630`)."""
    out_dir.mkdir(parents=True, exist_ok=True)

    p_ep077 = assets_dir / "style_master_ep077.jpg"
    p_ep025 = assets_dir / "style_master_ep025.jpg"
    p_mage = clean_cuts_dir / "ep033" / "cut_04.png"
    p_warlock = clean_cuts_dir / "ep045" / "cut_04.png"

    # Also refresh committed tight-cropped showcase files for `/en/` hero spread consistency
    if p_ep025.exists():
        with Image.open(p_ep025) as raw:
            _crop_art_tight(raw, pad_ratio=0.02).save(out_dir / "showcase_dice.jpg", format="JPEG", quality=94)
    if p_ep077.exists():
        with Image.open(p_ep077) as raw:
            _crop_art_tight(raw, pad_ratio=0.0).save(out_dir / "showcase_paladin.jpg", format="JPEG", quality=94)
    if p_mage.exists():
        with Image.open(p_mage) as raw:
            _crop_art_tight(raw, pad_ratio=0.01).save(out_dir / "showcase_mage.png", format="PNG", optimize=True)
    if p_warlock.exists():
        with Image.open(p_warlock) as raw:
            cropped = _crop_art_tight(raw, pad_ratio=0.0)
            # Trim only outer faint vertical gloom lines (10% left, 5% right) so both Warlock and Voidwalker stay 100% unclipped
            trim_l = int(round(cropped.width * 0.10))
            trim_r = int(round(cropped.width * 0.05))
            if cropped.width - trim_l - trim_r > 120:
                cropped = cropped.crop((trim_l, 0, cropped.width - trim_r, cropped.height))
            cropped.save(out_dir / "showcase_warlock.png", format="PNG", optimize=True)
    (out_dir / "showcase_orc.png").unlink(missing_ok=True)

    # =========================================================================
    # 1. X Header Banner (1500 x 500) — Editorial Manga Triptych on Pure #FFFFFF
    #    Bottom-left X avatar safe zone (x: 0..315, y: 310..500) kept 100% open.
    # =========================================================================
    W, H = 1500, 500
    hdr = Image.new("RGB", (W, H), PURE_WHITE)
    d = ImageDraw.Draw(hdr)

    # Left editorial masthead typography (x = 56..540)
    lx = 58
    f_mono_sm = _load_editorial_font(15, style="mono")
    f_wordmark = _load_editorial_font(66, style="black")
    f_sub = _load_editorial_font(20, style="regular")
    f_meta_b = _load_editorial_font(18, style="bold")
    f_meta_url = _load_editorial_font(17, style="mono")

    # Small clean edition line
    d.text((lx, 56), "ORIGINAL COMIC STRIPS", font=f_mono_sm, fill=EDITORIAL_MUTED)

    # Crisp monochrome editorial wordmark (zero gimmicky highlight colors!)
    _draw_tracked_text(d, (lx - 2, 88), "SlopWowToon", f_wordmark, EDITORIAL_INK, tracking=-2.4)

    # Single crisp editorial hairline rule
    d.line([(lx, 178), (lx + 72, 178)], fill=EDITORIAL_INK, width=3)

    # Plain, understated editorial descriptor (zero hype words!)
    d.text((lx, 200), "Six-panel fantasy MMO comedy strips.", font=f_sub, fill=EDITORIAL_INK)
    d.text((lx, 232), "Nine chibi adventurers. Pure white panels.", font=f_sub, fill=EDITORIAL_MUTED)

    # Handle & URL cleanly positioned at x >= 324 (100% clear of X's bottom-left circular avatar!)
    meta_x = 326
    d.line([(meta_x, 366), (528, 366)], fill=(224, 224, 220), width=1)
    d.text((meta_x, 382), X_HANDLE, font=f_meta_b, fill=EDITORIAL_INK)
    d.text((meta_x, 414), "slopwow.github.io/en", font=f_meta_url, fill=EDITORIAL_BLUE)

    # Right 4-panel authentic manga strip spread (x: 564..1474, y: 26..474, 3px #141414 frames)
    gap = 14
    # Left-center large square-ish feature panel: Tauren Druid + Giant Golden Loot Dice (`ep025`)
    _place_cut_in_panel(
        hdr,
        (564, 26, 1020, 474),
        p_ep025,
        mode="contain",
        pad_px=14,
        border_px=3.0,
    )
    # Top-right 2:1 cinema panel: Sparkling smug Undead Paladin (`ep077` — native ratio!)
    _place_cut_in_panel(
        hdr,
        (1020 + gap, 26, 1474, 250),
        p_ep077,
        mode="cover_bust",
        bottom_anchor=True,
        border_px=3.0,
    )
    # Bottom-right 2 crisp reaction panels side-by-side (`ep033` OOM Mage + `ep045` panicked Warlock & Voidwalker)
    sub_x0 = 1020 + gap
    sub_w = (1474 - sub_x0 - gap) // 2
    _place_cut_in_panel(
        hdr,
        (sub_x0, 250 + gap, sub_x0 + sub_w, 474),
        out_dir / "showcase_mage.png" if (out_dir / "showcase_mage.png").exists() else p_mage,
        mode="cover_fill",
        pad_px=6,
        bottom_anchor=True,
        border_px=3.0,
    )
    _place_cut_in_panel(
        hdr,
        (sub_x0 + sub_w + gap, 250 + gap, 1474, 474),
        out_dir / "showcase_warlock.png" if (out_dir / "showcase_warlock.png").exists() else p_warlock,
        mode="cover_fill",
        pad_px=6,
        bottom_anchor=True,
        border_px=3.0,
    )

    header_path = out_dir / "header_banner_1500x500.png"
    hdr.save(header_path, format="PNG", optimize=True)

    # =========================================================================
    # 2. OpenGraph / X Summary Large Image Card (1200 x 630)
    # =========================================================================
    OW, OH = 1200, 630
    og = Image.new("RGB", (OW, OH), PURE_WHITE)
    od = ImageDraw.Draw(og)

    olx = 56
    f_og_mono = _load_editorial_font(15, style="mono")
    f_og_title = _load_editorial_font(64, style="black")
    f_og_sub = _load_editorial_font(22, style="regular")
    f_og_url = _load_editorial_font(19, style="mono")

    od.text((olx, 82), "ORIGINAL COMIC STRIPS", font=f_og_mono, fill=EDITORIAL_MUTED)
    _draw_tracked_text(od, (olx - 2, 118), "SlopWowToon", f_og_title, EDITORIAL_INK, tracking=-2.2)
    od.line([(olx, 210), (olx + 72, 210)], fill=EDITORIAL_INK, width=3)

    od.text((olx, 238), "Six-panel fantasy MMO comedy.", font=f_og_sub, fill=EDITORIAL_INK)
    od.text((olx, 274), "Nine chibi heroes, pure white panels,", font=f_og_sub, fill=EDITORIAL_MUTED)
    od.text((olx, 306), "free to read in your browser.", font=f_og_sub, fill=EDITORIAL_MUTED)

    od.line([(olx, 494), (508, 494)], fill=(224, 224, 220), width=1)
    od.text((olx, 514), X_HANDLE, font=_load_editorial_font(20, style="bold"), fill=EDITORIAL_INK)
    od.text((olx, 548), "slopwow.github.io/en", font=f_og_url, fill=EDITORIAL_BLUE)

    # Right 2-panel stacked manga spread (x: 552..1164, y: 36..594)
    og_gap = 16
    _place_cut_in_panel(
        og,
        (552, 36, 1164, 308),
        p_ep077,
        mode="cover_bust",
        bottom_anchor=True,
        border_px=3.0,
    )
    _place_cut_in_panel(
        og,
        (552, 308 + og_gap, 1164, 594),
        p_ep025,
        mode="contain",
        pad_px=14,
        border_px=3.0,
    )

    og_path = out_dir / "og_card_1200x630.png"
    og.save(og_path, format="PNG", optimize=True)
    return header_path, og_path


def render_x_end_cta_card(
    ep: EnEpisodeRecord,
    assets_dir: Path,
    out_path: Path,
) -> Path:
    """Render a refined editorial manga 4th swipe card (`900x1320`) for X multi-image posts."""
    w, h = 900, 1320
    canvas = Image.new("RGB", (w, h), PURE_WHITE)
    d = ImageDraw.Draw(canvas)
    cx = w / 2.0

    # Outer crisp manga page border
    draw_4x_rect_border(canvas, (36, 36, w - 36, h - 36), stroke_px=3.0, color=EDITORIAL_INK)

    f_mono = _load_editorial_font(18, style="mono")
    f_logo = _load_editorial_font(68, style="black")
    f_sub = _load_editorial_font(24, style="regular")
    f_cta = _load_editorial_font(26, style="bold")
    f_url = _load_editorial_font(24, style="mono")

    kicker = f"END OF EP.{ep.episode_number:02d}  /  {ep.title.upper()}"
    kw = float(d.textlength(kicker, font=f_mono))
    d.text((round(cx - kw / 2), 96), kicker, font=f_mono, fill=EDITORIAL_MUTED)

    # Center framed manga panel using iconic ep077 or ep025 cut
    panel_art = assets_dir / ("style_master_ep077.jpg" if ep.episode_number % 2 == 1 else "style_master_ep025.jpg")
    _place_cut_in_panel(
        canvas,
        (96, 168, w - 96, 628),
        panel_art,
        mode="cover_bust" if ep.episode_number % 2 == 1 else "contain",
        pad_px=20,
        bottom_anchor=(ep.episode_number % 2 == 1),
        border_px=3.0,
    )

    # Centered clean monochrome wordmark
    logo_txt = "SlopWowToon"
    lw = sum(float(d.textlength(ch, font=f_logo)) for ch in logo_txt) - 2.2 * (len(logo_txt) - 1)
    _draw_tracked_text(d, (cx - lw / 2, 704), logo_txt, f_logo, EDITORIAL_INK, tracking=-2.2)

    d.line([(cx - 48, 804), (cx + 48, 804)], fill=EDITORIAL_INK, width=3)

    sub1 = "Original six-panel fantasy MMO comedy strips."
    w1 = float(d.textlength(sub1, font=f_sub))
    d.text((round(cx - w1 / 2), 838), sub1, font=f_sub, fill=EDITORIAL_MUTED)

    # Solid dark editorial CTA box (sharp 4px corner — zero bubbly pill!)
    bx0, by0, bx1, by1 = 186, 938, w - 186, 1020
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=4, fill=EDITORIAL_INK)
    cta_txt = f"Follow {X_HANDLE} on X"
    cw = float(d.textlength(cta_txt, font=f_cta))
    cbb = d.textbbox((0, 0), cta_txt, font=f_cta)
    d.text(
        (round(cx - cw / 2), round((by0 + by1) / 2 - (cbb[3] - cbb[1]) / 2 - cbb[1])),
        cta_txt,
        font=f_cta,
        fill=PURE_WHITE,
    )

    # Crisp outlined archive link box
    ux0, uy0, ux1, uy1 = 186, 1048, w - 186, 1126
    d.rounded_rectangle([ux0, uy0, ux1, uy1], radius=4, fill=PURE_WHITE, outline=EDITORIAL_INK, width=2)
    url_txt = "slopwow.github.io/en"
    uw = float(d.textlength(url_txt, font=f_url))
    ubb = d.textbbox((0, 0), url_txt, font=f_url)
    d.text(
        (round(cx - uw / 2), round((uy0 + uy1) / 2 - (ubb[3] - ubb[1]) / 2 - ubb[1])),
        url_txt,
        font=f_url,
        fill=EDITORIAL_BLUE,
    )

    foot = "Read every strip free in your browser."
    fw = float(d.textlength(foot, font=f_mono))
    d.text((round(cx - fw / 2), 1184), foot, font=f_mono, fill=EDITORIAL_MUTED)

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
    """Export local X upload-ready page packs and vertical-scroll thread guide into `data/x_kit/`."""
    from wow_sloptoon.x_publisher import format_x_thread

    x_kit_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = project_root / "assets"
    posts_root = x_kit_dir / "posts"
    if posts_root.exists():
        shutil.rmtree(posts_root)
    posts_root.mkdir(parents=True, exist_ok=True)
    ordered_desc = sorted(en_records, key=lambda r: r.episode_number, reverse=True)
    top_ep_id = ordered_desc[0].episode_id if ordered_desc else "en001"
    ep_count = len(ordered_desc)

    guide_lines = [
        "# SlopWowToon (`@slopwowtoon`) X (Twitter) Launch & Upload Kit",
        "",
        "## 1. X Account Setup (1-Minute Copy-Paste)",
        "",
        "| Field | Recommended Value |",
        "| :--- | :--- |",
        "| **Handle (Username)** | `@slopwowtoon` (Backup: `@slopwowtoons`, `@slopwow_comics`) |",
        "| **Display Name** | `SlopWowToon` |",
        "| **Bio (123 chars)** | `Original fantasy MMO comedy webtoons in 6 languages (EN/DE/FR/ES/ZH/KO). Nine chibi adventurers. Archive: slopwow.github.io` |",
        "| **Location** | `Azeroth` |",
        "| **Website** | `https://slopwow.github.io/` |",
        "| **Profile Photo (800×800)** | `assets/x_branding/profile_avatar_800x800.png` (Alt: `profile_avatar_alt_dice_800x800.png`) |",
        "| **Header Banner (1500×500)** | `assets/x_branding/header_banner_1500x500.png` |",
        "",
        "## 2. Pinned Intro Post",
        "",
        "```text",
        "SlopWowToon: original six-panel fantasy MMO comedy webtoons in 6 languages (EN/DE/FR/ES/ZH/KO).",
        "",
        f"Nine chibi adventurers, pure white panels, zero filler. Read all {ep_count} strips free:",
        "https://slopwow.github.io/",
        "",
        "#WorldOfWarcraft #WoWClassic #Webcomic #MMORPG",
        "```",
        "",
        f"*(Attach `assets/x_branding/og_card_1200x630.png` or `data/x_kit/posts/{top_ep_id}/1_page_1.jpg`)*",
        "",
        "## 3. Ready-to-Post Vertical-Scroll Webtoon Threads (Default Mode: `mode=thread`)",
        "",
        "Post each episode as an N-part X thread (`+ Add post` -> `Post all`) with **1 uncropped `900×1320` page per tweet** so readers scroll vertically like a webtoon (zero external link in Tweet 1; archive link + hashtags in the final tweet).",
        "",
    ]

    for ep in ordered_desc:
        ep_pack_dir = posts_root / ep.episode_id
        ep_pack_dir.mkdir(parents=True, exist_ok=True)
        copied_pages: list[Path] = []
        for idx, p_rel in enumerate(ep.page_images_rel, start=1):
            src = project_root / p_rel
            if src.exists():
                ext = src.suffix.lower() or ".png"
                dst = ep_pack_dir / f"{idx}_page_{idx}{ext}"
                shutil.copy2(src, dst)
                copied_pages.append(dst)
        # Keep legacy 4_follow_cta.png for optional `--mode single` fallback
        render_x_end_cta_card(ep, assets_dir, ep_pack_dir / "4_follow_cta.png")

        thread_tweets = format_x_thread(ep, copied_pages)
        guide_lines.append(
            f"### EP.{ep.episode_number:02d} — {ep.title} (`data/x_kit/posts/{ep.episode_id}/`, {len(thread_tweets)}-part thread)"
        )
        for item in thread_tweets:
            img_label = item.image_path.name if item.image_path else "(none)"
            guide_lines.extend([
                f"- **Tweet {item.index}/{item.total}** (attach `{img_label}`, {item.weighted_chars}/280 chars):",
                "```text",
                item.text,
                "```",
            ])
        guide_lines.append("")

    guide_path = x_kit_dir / "X_SETUP_AND_POSTS.md"
    guide_path.write_text("\n".join(guide_lines), encoding="utf-8")
    return guide_path
