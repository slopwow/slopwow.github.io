"""Tests for SlopWowToon English Global Edition (`/en/`) and X branding assets."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

from wow_sloptoon.composer import build_header, render_watermark_footer
from wow_sloptoon.en_edition import EN_CAST_PROFILES, X_HANDLE, load_en_episodes
from wow_sloptoon.models import ComicCut, EpisodeScript

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_HREF_SRC_RE = re.compile(r"""(?:href|src)=["']([^"']+)["']""")

_FORBIDDEN_EN_TERMS: tuple[str, ...] = (
    "dcinside",
    "gall.dcinside.com",
    "포에버갤",
    "디시",
    "개념글",
    "념글",
    "inven",
    "publish.html",
    "upload_pack",
)


def _assert_local_links_ok(html_path: Path) -> None:
    content = html_path.read_text(encoding="utf-8")
    refs = _HREF_SRC_RE.findall(content)
    assert refs, f"No links found in {html_path}"
    for raw in refs:
        ref = raw.strip()
        if (
            not ref
            or ref.startswith("#")
            or ref.startswith("http://")
            or ref.startswith("https://")
            or ref.startswith("mailto:")
            or ref.startswith("data:")
        ):
            continue
        clean = urlsplit(ref).path
        if not clean:
            continue
        target = (html_path.parent / clean).resolve()
        assert target.exists() and target.is_file(), f"Broken link '{raw}' in {html_path} -> {target}"


def test_en_episodes_index_and_zero_overlap_audits() -> None:
    en_json = PROJECT_ROOT / "data" / "en" / "episodes.json"
    assert en_json.exists(), "Missing data/en/episodes.json"
    records = load_en_episodes(en_json)
    assert len(records) >= 8, f"Expected >= 8 English original episodes, got {len(records)}"

    for rec in records:
        ep_dir = PROJECT_ROOT / "data" / "en" / "episodes" / rec.episode_id
        assert (PROJECT_ROOT / rec.full_image_rel).exists()
        assert (PROJECT_ROOT / rec.thumb_image_rel).exists()
        assert len(rec.page_images_rel) >= 2
        for p_rel in rec.page_images_rel:
            assert (PROJECT_ROOT / p_rel).exists()

        audit = json.loads((ep_dir / "audit.json").read_text(encoding="utf-8"))
        assert audit["passed"] is True, f"{rec.episode_id} audit failed"
        assert audit["total_overlap_px"] == 0, f"{rec.episode_id} bubble overlap != 0"
        assert audit["total_tooltip_overlap_px"] == 0, f"{rec.episode_id} tooltip overlap != 0"


def test_en_site_zero_dc_gallery_references_and_links_valid() -> None:
    en_json = PROJECT_ROOT / "data" / "en" / "episodes.json"
    records = load_en_episodes(en_json)
    en_site = PROJECT_ROOT / "site" / "en"
    assert en_site.exists(), "Missing built site/en/ directory"

    html_pages = [
        en_site / "index.html",
        en_site / "episode.html",
        en_site / "cast.html",
        *(en_site / "episodes" / f"{rec.episode_id}.html" for rec in records),
    ]
    for page in html_pages:
        assert page.exists(), f"Missing English site page: {page}"
        _assert_local_links_ok(page)
        text = page.read_text(encoding="utf-8")
        low = text.lower()
        for forbidden in _FORBIDDEN_EN_TERMS:
            assert forbidden not in low, f"Forbidden term '{forbidden}' leaked into {page}"
        assert 'lang="en"' in text
        assert X_HANDLE in text
        assert 'name="twitter:card" content="summary_large_image"' in text

    cast_html = (en_site / "cast.html").read_text(encoding="utf-8")
    for prof in EN_CAST_PROFILES.values():
        assert prof.name in cast_html
        if prof.companion_name:
            assert prof.companion_name in cast_html

    en_css = (en_site / "assets" / "en_style.css").read_text(encoding="utf-8")
    assert "[hidden]" in en_css and "display: none !important" in en_css, (
        "en_style.css must enforce `[hidden] { display: none !important; }` so hidden reader views/cards never duplicate"
    )
    assert ".reader-tools .en-select" in en_css and "max-width: 100%" in en_css, (
        "en_style.css must constrain #epJumpSelect (.reader-tools .en-select) to prevent mobile horizontal scroll"
    )
    assert "overflow-x: clip;" in en_css and ".en-nav-links .lang-switcher" in en_css, (
        "en_style.css must wrap mobile nav links and keep language switcher inside narrow viewports"
    )

    sitemap_text = (PROJECT_ROOT / "site" / "sitemap.xml").read_text(encoding="utf-8")
    assert "slopwow.github.io/en/" in sitemap_text
    assert "slopwow.github.io/en/cast.html" in sitemap_text
    for rec in records:
        assert f"slopwow.github.io/en/episodes/{rec.episode_id}.html" in sitemap_text


def test_x_branding_assets_dimensions_and_en_composer_primitives() -> None:
    branding = PROJECT_ROOT / "assets" / "x_branding"
    expected_dims = {
        "profile_avatar_800x800.png": (800, 800),
        "profile_avatar_alt_dice_800x800.png": (800, 800),
        "header_banner_1500x500.png": (1500, 500),
        "og_card_1200x630.png": (1200, 630),
    }
    for fname, dims in expected_dims.items():
        p = branding / fname
        assert p.exists(), f"Missing X branding asset: {p}"
        with Image.open(p) as im:
            assert im.size == dims, f"{fname}: expected {dims}, got {im.size}"

    dummy_script = EpisodeScript(
        episode_number=1,
        source_post_no="en001",
        source_title="Sample Original Strip",
        source_url="",
        subtitle="Short English test subtitle",
        cuts=[
            ComicCut(cut_index=1, characters=["스카이본 마법사"], speaker="스카이본 마법사", dialogue="Hi!", visual_prompt="p"),
            ComicCut(cut_index=2, characters=["노움 도적"], speaker="노움 도적", dialogue="Hey!", visual_prompt="p"),
            ComicCut(cut_index=3, characters=["스카이본 마법사"], wordless=True, visual_prompt="p"),
            ComicCut(cut_index=4, characters=["노움 도적"], speaker="노움 도적", dialogue="Bye!", visual_prompt="p"),
        ],
    )
    hdr = build_header(dummy_script, lang="en")
    wm = render_watermark_footer(900, "slopwow.github.io/en", lang="en")
    assert hdr.size == (900, 244)
    assert wm.size == (900, 132)
