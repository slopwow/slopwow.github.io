"""Tests for 6-language global editions (`EN`, `DE`, `FR`, `ES`, `ZH`, `KR-Reddit`), language switcher, and X kits."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageDraw

from wow_sloptoon.composer import build_header, render_watermark_footer
from wow_sloptoon.global_editions import (
    GLOBAL_LOCALE_ORDER,
    GLOBAL_LOCALES,
    compose_multilingual_episode,
)
from wow_sloptoon.models import ComicCut, EpisodeScript

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_HREF_SRC_RE = re.compile(r"""(?:href|src)=["']([^"']+)["']""")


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


def test_all_six_global_locales_built_with_switcher_hreflang_and_valid_links() -> None:
    site_dir = PROJECT_ROOT / "site"
    sitemap_text = (site_dir / "sitemap.xml").read_text(encoding="utf-8")

    for code in GLOBAL_LOCALE_ORDER:
        loc = GLOBAL_LOCALES[code]
        loc_dir = site_dir / loc.route_dir
        assert loc_dir.exists(), f"Missing locale site directory: {loc_dir}"

        for page_name in ("index.html", "cast.html"):
            page = loc_dir / page_name
            assert page.exists(), f"Missing {page}"
            _assert_local_links_ok(page)
            text = page.read_text(encoding="utf-8")
            assert f'lang="{loc.html_lang}"' in text
            assert 'class="lang-switcher"' in text
            assert 'class="lang-menu"' in text
            assert 'hreflang="x-default"' in text
            for sibling_code in GLOBAL_LOCALE_ORDER:
                sib = GLOBAL_LOCALES[sibling_code]
                assert f'hreflang="{sib.hreflang}"' in text
                assert f'data-locale="{sibling_code}"' in text
            assert loc.x_handle in text

        assert f"slopwow.github.io/{loc.route_dir}/" in sitemap_text
        assert f"slopwow.github.io/{loc.route_dir}/cast.html" in sitemap_text


def test_per_country_x_branding_dimensions_and_composer_presets() -> None:
    for code in ("de", "fr", "es", "zh", "ko_reddit"):
        bdir = PROJECT_ROOT / "assets" / "x_branding" / code
        for fname, dims in (
            ("header_banner_1500x500.png", (1500, 500)),
            ("og_card_1200x630.png", (1200, 630)),
        ):
            p = bdir / fname
            assert p.exists(), f"Missing localized X branding asset: {p}"
            with Image.open(p) as im:
                assert im.size == dims, f"{p}: expected {dims}, got {im.size}"

        dummy = EpisodeScript(
            episode_number=1,
            source_post_no=f"{code}001",
            source_title="Test Strip",
            source_url="",
            subtitle="Test subtitle",
            cuts=[
                ComicCut(cut_index=1, characters=["오크 전사"], speaker="오크 전사", dialogue="Test!", visual_prompt="p"),
                ComicCut(cut_index=2, characters=["노움 도적"], speaker="노움 도적", dialogue="Ok!", visual_prompt="p"),
                ComicCut(cut_index=3, characters=["오크 전사"], wordless=True, visual_prompt="p"),
                ComicCut(cut_index=4, characters=["노움 도적"], speaker="노움 도적", dialogue="Done!", visual_prompt="p"),
            ],
        )
        hdr = build_header(dummy, lang=code)
        wm = render_watermark_footer(900, f"slopwow.github.io/{GLOBAL_LOCALES[code].route_dir}", lang=code)
        assert hdr.size == (900, 244)
        assert wm.size == (900, 132)


def test_compose_multilingual_episode_single_draw_six_languages_zero_overlap(tmp_path: Path) -> None:
    # Create 6 tiny pure-#FFFFFF synthetic cuts with small centered figures
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    raw_paths: dict[int, Path] = {}
    for idx in range(1, 7):
        im = Image.new("RGB", (800, 600), (255, 255, 255))
        d = ImageDraw.Draw(im)
        d.ellipse([300, 260, 500, 520], fill=(120, 180, 220), outline=(20, 20, 20), width=4)
        p = raw_dir / f"cut_{idx:02d}.png"
        im.save(p)
        raw_paths[idx] = p

    samples = {
        "en": ("Turn Around!", "A tank can't jump while watched.", "Turn around!\nDon't look!"),
        "de": ("Dreht euch um!", "Tank springt nicht bei Zuschauern.", "Dreht euch um!\nNicht gucken!"),
        "fr": ("Tournez-vous !", "Le tank ne saute pas sous regard.", "Tournez-vous !\nNe regardez pas !"),
        "es": ("¡Daos la vuelta!", "El tanque no salta si lo miran.", "¡Daos la vuelta!\n¡No miréis!"),
        "zh": ("大家先轉過去！", "坦克被盯著就跳不上去。", "大家先轉過去！\n別盯著我看！"),
        "ko_reddit": ("잠깐 뒤돌아 계세요!", "쳐다보면 점프 못 하는 탱커.", "님들 뒤돌아 계세요!\n보면 점프 못 함!"),
    }
    scripts: dict[str, EpisodeScript] = {}
    for code, (title, sub, dlg) in samples.items():
        scripts[code] = EpisodeScript(
            episode_number=1,
            source_post_no=f"{code}001",
            source_title=title,
            source_url="",
            subtitle=sub,
            cuts=[
                ComicCut(cut_index=1, layout_slot="top", characters=["오크 전사"], speaker="오크 전사", dialogue=dlg, visual_prompt="p"),
                ComicCut(cut_index=2, layout_slot="bottom", characters=["나이트엘프 사제"], speaker="나이트엘프 사제", dialogue=dlg, visual_prompt="p"),
                ComicCut(cut_index=3, layout_slot="top", characters=["오크 전사"], speaker="오크 전사", dialogue=dlg, visual_prompt="p"),
                ComicCut(cut_index=4, layout_slot="bottom", characters=["오크 전사"], wordless=True, visual_prompt="p"),
                ComicCut(cut_index=5, layout_slot="top", characters=["노움 도적"], speaker="노움 도적", dialogue=dlg, visual_prompt="p"),
                ComicCut(cut_index=6, layout_slot="bottom", characters=["오크 전사"], speaker="오크 전사", dialogue=dlg, visual_prompt="p"),
            ],
        )

    records = compose_multilingual_episode(
        raw_paths,
        scripts,
        project_root=tmp_path,
        story_key="reddit_wall_skip",
        subreddit="r/classicwow",
        created_at="2026-12-07T09:00:00Z",
    )
    assert set(records.keys()) == set(GLOBAL_LOCALE_ORDER)
    for code, rec in records.items():
        assert rec.story_key == "reddit_wall_skip"
        assert rec.subreddit == "r/classicwow"
        loc = GLOBAL_LOCALES[code]
        audit = json.loads((tmp_path / "data" / loc.data_dir_name / "episodes" / rec.episode_id / "audit.json").read_text(encoding="utf-8"))
        assert audit["passed"] is True
        assert audit["total_overlap_px"] == 0
        assert audit["total_tooltip_overlap_px"] == 0


def test_load_font_respects_active_font_lang_without_stale_lru_cache() -> None:
    """Switching _ACTIVE_FONT_LANG from en -> zh must not serve the en font cached under lang=None."""
    from wow_sloptoon.composer import _ACTIVE_FONT_LANG, load_font

    load_font.cache_clear()
    tok_en = _ACTIVE_FONT_LANG.set("en")
    try:
        f_en = load_font(13, weight="Medium")
    finally:
        _ACTIVE_FONT_LANG.reset(tok_en)

    tok_zh = _ACTIVE_FONT_LANG.set("zh")
    try:
        f_zh = load_font(13, weight="Medium")
    finally:
        _ACTIVE_FONT_LANG.reset(tok_zh)

    # On Windows where msjh.ttc exists, zh must resolve to msjh/msyh rather than stale NotoSansKR
    zh_path = str(getattr(f_zh, "path", "")).lower()
    en_path = str(getattr(f_en, "path", "")).lower()
    if Path("C:/Windows/Fonts/msjh.ttc").exists():
        assert "msjh" in zh_path or "msyh" in zh_path, f"Expected ZH font, got {zh_path} (en={en_path})"
        assert zh_path != en_path


def test_unified_slopwowtoon_brand_lock_across_all_locales() -> None:
    """Brand wordmark, hero title, and single English X handle must stay strictly unified across all 6 editions."""
    from wow_sloptoon.composer import LOCALE_COMPOSER_PRESETS

    site_dir = PROJECT_ROOT / "site"
    for code in GLOBAL_LOCALE_ORDER:
        loc = GLOBAL_LOCALES[code]
        assert loc.site_name == "SlopWowToon"
        assert loc.x_handle == "@slopwowtoon"
        assert loc.x_profile_url == "https://x.com/slopwowtoon"
        assert LOCALE_COMPOSER_PRESETS[code]["series_title"] == "SLOPWOWTOON"
        assert "@slopwowtoon_" not in LOCALE_COMPOSER_PRESETS[code]["wm_sub"]

        idx_html = (site_dir / loc.route_dir / "index.html").read_text(encoding="utf-8")
        assert "<title>SlopWowToon</title>" in idx_html
        assert '<h1 class="hero-h1">SlopWowToon</h1>' in idx_html
        assert 'class="hero-lead"' not in idx_html
        assert "@slopwowtoon_" not in idx_html
        assert "https://x.com/slopwowtoon" in idx_html
        low_html = idx_html.lower()
        for bad_term in ("hardcore", "wowhardcore", "하드코어", "專家模式"):
            assert bad_term not in low_html, f"Unreleased Hardcore term {bad_term!r} leaked into {loc.route_dir}/index.html"
        if code == "ko_reddit":
            for kr_bad in ("역수출", "레딧"):
                assert kr_bad not in idx_html, f"Forbidden KR label {kr_bad!r} leaked into reddit/index.html"


def test_all_six_global_locales_have_identical_count_order_and_episode_numbers() -> None:
    """All 6 global country editions must stay 100% synchronized in count, order, episode_number, and story_key."""
    from wow_sloptoon.global_editions import load_global_episodes

    en_records = load_global_episodes(PROJECT_ROOT / "data" / GLOBAL_LOCALES["en"].data_dir_name / "episodes.json")
    assert len(en_records) >= 1
    expected_nums = list(range(1, len(en_records) + 1))
    expected_keys = [r.story_key for r in en_records]
    assert [r.episode_number for r in en_records] == expected_nums, "EN episode numbers must be contiguous 1..N"
    assert all(bool(k) for k in expected_keys), "Every global episode must have a non-empty story_key"
    assert len(set(expected_keys)) == len(expected_keys), "Duplicate story_key in EN global archive"

    for code in GLOBAL_LOCALE_ORDER:
        loc = GLOBAL_LOCALES[code]
        data_dir = PROJECT_ROOT / "data" / loc.data_dir_name
        recs = load_global_episodes(data_dir / "episodes.json")
        assert len(recs) == len(en_records), (
            f"[{code}] episode count {len(recs)} != EN count {len(en_records)}"
        )
        assert [r.episode_number for r in recs] == expected_nums, (
            f"[{code}] episode_number sequence mismatch vs 1..{len(en_records)}"
        )
        assert [r.story_key for r in recs] == expected_keys, (
            f"[{code}] story_key order mismatch vs EN"
        )
        assert [r.episode_id for r in recs] == [f"{loc.ep_prefix}{n:03d}" for n in expected_nums], (
            f"[{code}] episode_id sequence mismatch"
        )
        ep_dirs = sorted(p.name for p in (data_dir / "episodes").iterdir() if p.is_dir())
        assert ep_dirs == [r.episode_id for r in recs], (
            f"[{code}] orphan or missing episode directories: {ep_dirs}"
        )
        site_json = json.loads((PROJECT_ROOT / "site" / loc.route_dir / "data" / "episodes.json").read_text(encoding="utf-8"))
        assert len(site_json) == len(en_records), f"site/{loc.route_dir}/data/episodes.json count mismatch"
        assert [r["episode_number"] for r in site_json] == expected_nums
        assert [r["story_key"] for r in site_json] == expected_keys

