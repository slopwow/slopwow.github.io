"""Unit & integration tests for the 6-language DCCon-style Reaction Sticker Pack."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

from PIL import Image, ImageChops

from wow_sloptoon.reaction_pack import (
    CURATED_STICKERS,
    STICKER_LOCALE_ORDER,
    STICKER_SIZE,
    STICKER_WATERMARK_TEXT,
    STICKERS_UI,
    build_reaction_packs,
    render_sticker_png,
    render_stickers_page_html,
)

_HANGUL_RE = re.compile(r"[가-힣]")
_FORBIDDEN_META_RE = re.compile(r"(?:dcinside|포에버갤|디시|r/classicwow|r/wow|reddit)", re.IGNORECASE)


def test_curated_stickers_metadata_and_locale_hygiene() -> None:
    assert len(CURATED_STICKERS) == 20
    ids = [s.id for s in CURATED_STICKERS]
    orders = [s.order for s in CURATED_STICKERS]
    assert len(set(ids)) == len(CURATED_STICKERS)
    assert orders == list(range(1, 21))

    for spec in CURATED_STICKERS:
        for loc in STICKER_LOCALE_ORDER:
            cap = spec.captions.get(loc, "").strip()
            assert cap, f"Missing {loc} caption for sticker {spec.id}"
            assert not _FORBIDDEN_META_RE.search(cap), f"Meta leak in {spec.id}[{loc}]: {cap}"
            if loc != "ko":
                assert not _HANGUL_RE.search(cap), f"Hangul leak in {spec.id}[{loc}]: {cap}"

    for loc in STICKER_LOCALE_ORDER:
        loc_caps = [spec.captions.get(loc, "").strip() for spec in CURATED_STICKERS]
        assert len(set(loc_caps)) == len(CURATED_STICKERS), f"Duplicate caption in {loc}: {loc_caps}"
        ui = STICKERS_UI[loc]
        for key, val in ui.items():
            assert val.strip(), f"Empty UI string {loc}.{key}"
            if loc != "ko":
                assert not _HANGUL_RE.search(val), f"Hangul leak in STICKERS_UI[{loc}].{key}: {val}"


def test_render_sticker_png_captioned_and_clean(tmp_path: Path) -> None:
    sample = Image.new("RGB", (400, 360), (255, 255, 255))
    # Draw a synthetic colored chibi block in the center
    for y in range(60, 320):
        for x in range(80, 320):
            sample.putpixel((x, y), (92, 168, 240))

    cap_path = render_sticker_png(
        sample,
        tmp_path / "en_oom.png",
        caption="OOM",
        locale_code="en",
        accent_rgb=(14, 165, 233),
    )
    clean_path = render_sticker_png(
        sample,
        tmp_path / "clean_oom.png",
        caption=None,
        locale_code="en",
        accent_rgb=(14, 165, 233),
    )

    assert STICKER_WATERMARK_TEXT == ""
    assert cap_path.exists() and clean_path.exists()
    with Image.open(cap_path) as im_cap, Image.open(clean_path) as im_clean:
        assert im_cap.size == (STICKER_SIZE, STICKER_SIZE)
        assert im_clean.size == (STICKER_SIZE, STICKER_SIZE)
        diff = ImageChops.difference(im_cap.convert("RGB"), im_clean.convert("RGB"))
        assert diff.getbbox() is not None
        # Verify bottom-right inner corner has ZERO watermark pixels (pure white #FFFFFF)
        corner_box = im_cap.convert("RGB").crop((380, 470, 488, 492))
        extrema = corner_box.getextrema()
        assert all(lo >= 250 for lo, _ in extrema), f"Unexpected watermark/ink in bottom-right: {extrema}"


def test_build_reaction_packs_from_repo_archive(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    out_site = tmp_path / "site"
    res = build_reaction_packs(
        repo_root,
        site_dir=out_site,
        locales=("en", "zh"),
        persist_local_pack=False,
    )
    manifest = res["manifest"]
    assert manifest["sticker_count"] == 20
    assert manifest["skipped_ids"] == []

    clean_zip = out_site / "assets" / "stickers" / "clean" / "slopwow_stickers_clean.zip"
    en_zip = out_site / "en" / "assets" / "stickers" / "slopwow_stickers_en.zip"
    zh_zip = out_site / "zh" / "assets" / "stickers" / "slopwow_stickers_zh.zip"
    for zp in (clean_zip, en_zip, zh_zip):
        assert zp.exists()
        with zipfile.ZipFile(zp, "r") as zf:
            names = zf.namelist()
            assert len(names) == 20
            assert all(n.endswith(".png") for n in names)

    html_text = render_stickers_page_html(
        locale_code="en",
        html_lang="en",
        site_name="SlopWowToon",
        ep_prefix="en",
        available_episode_numbers={1, 10, 18},
        pack_data=res["locales"]["en"],
        head_meta_html='<meta name="description" content="Stickers">',
        head_assets_html="",
        nav_html="<header></header>",
        footer_html="<footer></footer>",
        en_js_src="assets/en_app.js",
        embedded_json="{}",
    )
    assert "<title>WoW Reaction Sticker Pack | SlopWowToon</title>" in html_text
    assert "slopwow_stickers_en.zip" in html_text
    assert "slopwow_stickers_clean.zip" in html_text
    assert "episodes/en010.html" in html_text
    assert "js-copy-sticker" in html_text
    assert "ClipboardItem" in html_text
