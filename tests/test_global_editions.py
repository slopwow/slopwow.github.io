"""Tests for 6-language flagship editions (`EN`, `DE`, `FR`, `ES`, `ZH`, `KO`), language switcher, ads readiness, and X publisher."""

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

        for page_name in ("index.html", "cast.html", "about.html", "privacy.html"):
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
            assert "/reddit/" not in text.lower(), f"Retired /reddit/ route leaked into {page}"

        assert f"slopwow.github.io/{loc.route_dir}/" in sitemap_text
        assert f"slopwow.github.io/{loc.route_dir}/cast.html" in sitemap_text
        assert f"slopwow.github.io/{loc.route_dir}/about.html" in sitemap_text
        assert f"slopwow.github.io/{loc.route_dir}/privacy.html" in sitemap_text
    assert "/reddit/" not in sitemap_text.lower(), "Retired /reddit/ route leaked into sitemap.xml"
    assert "/episodes/ep" not in sitemap_text, "Retired legacy DC episode URL leaked into sitemap.xml"


def test_per_country_x_branding_dimensions_and_composer_presets() -> None:
    for code in ("de", "fr", "es", "zh", "ko"):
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
        "ko": ("잠깐 뒤돌아 계세요!", "쳐다보면 점프 못 하는 탱커.", "님들 뒤돌아 계세요!\n보면 점프 못 함!"),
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
        if code == "ko":
            for kr_bad in ("역수출", "레딧"):
                assert kr_bad not in idx_html, f"Forbidden KR label {kr_bad!r} leaked into ko/index.html"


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


def test_all_six_global_locales_zero_overlap_valid_episode_links_and_zero_forbidden_content() -> None:
    """Close verification blind spots across ALL 6 locales: audits, episode HTML links, scripts, and forbidden leaks."""
    from wow_sloptoon.global_culture import audit_global_script
    from wow_sloptoon.global_editions import load_global_episodes

    site_dir = PROJECT_ROOT / "site"
    hardcore_terms = ("hardcore", "wowhardcore", "하드코어", "專家模式")

    for code in GLOBAL_LOCALE_ORDER:
        loc = GLOBAL_LOCALES[code]
        data_dir = PROJECT_ROOT / "data" / loc.data_dir_name
        recs = load_global_episodes(data_dir / "episodes.json")
        loc_site = site_dir / loc.route_dir

        for rec in recs:
            ep_dir = data_dir / "episodes" / rec.episode_id
            audit = json.loads((ep_dir / "audit.json").read_text(encoding="utf-8"))
            assert audit["passed"] is True, f"[{code}/{rec.episode_id}] compose audit failed"
            assert audit["total_overlap_px"] == 0, f"[{code}/{rec.episode_id}] bubble overlap != 0"
            assert audit["total_tooltip_overlap_px"] == 0, f"[{code}/{rec.episode_id}] tooltip overlap != 0"

            disk_rec = json.loads((ep_dir / "record.json").read_text(encoding="utf-8"))
            assert disk_rec["episode_id"] == rec.episode_id
            assert disk_rec["episode_number"] == rec.episode_number
            assert disk_rec["story_key"] == rec.story_key

            sc = EpisodeScript.model_validate_json((ep_dir / "script.json").read_text(encoding="utf-8"))
            sc_audit = audit_global_script(sc, locale_code=code)
            assert sc_audit["passed"], f"[{code}/{rec.episode_id}] script audit failed: {sc_audit['errors']}"

            ep_html_path = loc_site / "episodes" / f"{rec.episode_id}.html"
            assert ep_html_path.exists(), f"Missing {ep_html_path}"
            _assert_local_links_ok(ep_html_path)
            ep_html = ep_html_path.read_text(encoding="utf-8")
            low_html = ep_html.lower()
            for term in hardcore_terms:
                assert term not in low_html, f"Hardcore term {term!r} leaked into {ep_html_path}"
            assert "@slopwowtoon_" not in ep_html, f"Sub-handle leaked into {ep_html_path}"
            assert "r/classicwow" not in low_html and "r/wow" not in low_html, (
                f"Public subreddit meta leaked into {ep_html_path}"
            )
            if code == "ko":
                for kr_bad in ("역수출", "레딧"):
                    assert kr_bad not in ep_html, f"Forbidden KR label {kr_bad!r} leaked into {ep_html_path}"
            assert 'class="episode-notes-card"' in ep_html, f"SEO/ad text notes card missing in {ep_html_path}"
            assert 'data-ad-slot="reader_bottom"' in ep_html, f"Ad slot container missing in {ep_html_path}"

    # Verify site/en/episode.html also carries hreflang alternates
    en_latest_html = (site_dir / "en" / "episode.html").read_text(encoding="utf-8")
    assert 'hreflang="x-default"' in en_latest_html
    assert 'hreflang="de"' in en_latest_html


def test_compose_multilingual_episode_is_atomic_and_rejects_partial_or_mismatched(tmp_path: Path) -> None:
    """Mid-loop failure or partial locale sets must never leave half-written desynchronized locale directories."""
    import pytest

    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    raw_paths: dict[int, Path] = {}
    for idx in range(1, 5):
        im = Image.new("RGB", (800, 600), (255, 255, 255))
        d = ImageDraw.Draw(im)
        d.ellipse([300, 260, 500, 520], fill=(120, 180, 220), outline=(20, 20, 20), width=4)
        p = raw_dir / f"cut_{idx:02d}.png"
        im.save(p)
        raw_paths[idx] = p

    def _mk_script(num: int, dlg: str) -> EpisodeScript:
        return EpisodeScript(
            episode_number=num,
            source_post_no="test01",
            source_title="Clean Test Title",
            source_url="",
            subtitle="Clean short subtitle.",
            cuts=[
                ComicCut(cut_index=1, layout_slot="top", characters=["오크 전사"], speaker="오크 전사", dialogue=dlg, visual_prompt="Dynamic action pose on white."),
                ComicCut(cut_index=2, layout_slot="bottom", characters=["나이트엘프 사제"], speaker="나이트엘프 사제", dialogue=dlg, visual_prompt="Dynamic reaction pose on white."),
                ComicCut(cut_index=3, layout_slot="top", characters=["오크 전사"], wordless=True, visual_prompt="Big deadpan close-up on white."),
                ComicCut(cut_index=4, layout_slot="bottom", characters=["노움 도적"], speaker="노움 도적", dialogue=dlg, visual_prompt="Punchline finale pose on white."),
            ],
        )

    # 1. Partial locale set rejected when allow_partial=False (default)
    with pytest.raises(ValueError, match="All 6 global locales are required"):
        compose_multilingual_episode(
            raw_paths,
            {"en": _mk_script(1, "Hello!\nTest!")},
            project_root=tmp_path,
            story_key="forever_test_atomic",
            created_at="2026-12-08T00:00:00Z",
        )

    # 2. Mismatched episode_number across locales rejected before writing anything
    mismatched = {code: _mk_script(2 if code == "zh" else 1, "Hi!\nOk!") for code in GLOBAL_LOCALE_ORDER}
    with pytest.raises(ValueError, match="episode_number mismatch"):
        compose_multilingual_episode(
            raw_paths,
            mismatched,
            project_root=tmp_path,
            story_key="forever_test_atomic",
            created_at="2026-12-08T00:00:00Z",
        )
    assert not (tmp_path / "data" / "en" / "episodes" / "en001").exists()


def test_item_tooltip_non_korean_locale_never_injects_korean_wowhead_stats() -> None:
    """Non-Korean locales must never pull Korean Wowhead/built-in Korean text even if wowhead_item_id is set."""
    from wow_sloptoon.item_tooltip import resolve_tooltip_spec
    from wow_sloptoon.models import ItemTooltipSpec

    spec = ItemTooltipSpec(item_name="Whitemane's Chapeau", wowhead_item_id=7720)
    resolved_en = resolve_tooltip_spec(spec, fetch_network=False, lang="en")
    assert resolved_en.slot_left == ""
    assert resolved_en.lines == []
    assert resolved_en.icon_name  # Still borrows icon name safely without Korean text

    resolved_ko = resolve_tooltip_spec(spec, fetch_network=False, lang="ko")
    assert resolved_ko.slot_left == "머리"
    assert len(resolved_ko.lines) >= 1


def test_global_scout_disqualifies_hardcore_subreddit_without_literal_title_keyword() -> None:
    """A r/wowhardcore post must be disqualified even when its title/body omits the literal word 'hardcore'."""
    from wow_sloptoon.global_scout import GlobalCommunityPost, evaluate_universal_story

    post = GlobalCommunityPost(
        source_id="reddit_hc_01",
        culture_code="en",
        source_lang="en",
        community="r/wowhardcore",
        title="Our tank pulled 3 dungeon packs and blamed the healer!",
        body="We were running Deadmines when the tank charged three rooms and died instantly.",
        url="https://www.reddit.com/r/wowhardcore/comments/abc123/test/",
        likes=500,
        comments_count=80,
    )
    ev = evaluate_universal_story(post)
    assert ev.verdict == "SKIP"
    assert "hardcore_unreleased_in_forever" in ev.disqualifiers


def test_global_workflow_prep_cuts_publish_global_and_x_kit_jpg_extensions(tmp_path: Path) -> None:
    """End-to-end test for GlobalEpisodeBundle -> prep_global_cuts -> publish_global_bundle -> X kit JPG extensions."""
    import shutil

    from wow_sloptoon.global_workflow import prep_global_cuts, publish_global_bundle
    from wow_sloptoon.x_branding import build_x_launch_kit
    from wow_sloptoon.en_edition import load_en_episodes

    # Stage minimal assets into tmp_path so ref_composer & artist & x_branding work offline
    shutil.copytree(PROJECT_ROOT / "assets" / "turnarounds", tmp_path / "assets" / "turnarounds")
    for fname in ("style_master_ep077.jpg", "style_master_ep025.jpg", "diorama_style_ref.jpg"):
        src = PROJECT_ROOT / "assets" / fname
        if src.exists():
            shutil.copy2(src, tmp_path / "assets" / fname)

    example_bundle = PROJECT_ROOT / ".agents" / "skills" / "slopwow-produce" / "references" / "bundle_example.json"
    assert example_bundle.exists(), "Workspace skill reference bundle_example.json must exist"

    # Stage 1 prep-cuts (cut_01 brief)
    s1 = prep_global_cuts(example_bundle, project_root=tmp_path)
    assert s1["mode"] == "fresh_draw"
    assert s1["stage"] == 1
    assert s1["episode_number"] == 1
    assert len(s1["briefs"]) == 1
    assert s1["briefs"][0]["cut_index"] == 1
    assert Path(s1["briefs"][0]["ref2_path"]).exists()

    # Create synthetic cut_01..cut_04 PNGs
    raw_dir = Path(s1["raw_dir"])
    for idx in range(1, 5):
        im = Image.new("RGB", (800, 600), (255, 255, 255))
        d = ImageDraw.Draw(im)
        d.ellipse([300, 260, 500, 520], fill=(120, 180, 220), outline=(20, 20, 20), width=4)
        im.save(raw_dir / f"cut_{idx:02d}.png")

    # Stage 2 prep-cuts (cut_02..04 with anchor)
    s2 = prep_global_cuts(example_bundle, project_root=tmp_path, anchor_path=raw_dir / "cut_01.png")
    assert s2["stage"] == 2
    assert [b["cut_index"] for b in s2["briefs"]] == [2, 3, 4]

    # Publish atomically across all 6 locales (skip site/x_kit here; test x_kit separately below)
    pub = publish_global_bundle(
        example_bundle,
        raw_dir=raw_dir,
        project_root=tmp_path,
        rebuild_x_kit=False,
        rebuild_site=False,
    )
    assert pub["episode_number"] == 1
    assert set(pub["episodes"].keys()) == set(GLOBAL_LOCALE_ORDER)

    # Verify EN used Q90 JPG pages and build_x_launch_kit preserves .jpg extension (no JPG-in-PNG corruption)
    en_recs = load_en_episodes(tmp_path / "data" / "en" / "episodes.json")
    assert len(en_recs) == 1
    assert all(p.endswith(".jpg") for p in en_recs[0].page_images_rel)
    kit_md = build_x_launch_kit(
        en_recs,
        project_root=tmp_path,
        branding_dir=tmp_path / "assets" / "x_branding",
        x_kit_dir=tmp_path / "data" / "x_kit",
    )
    assert kit_md.exists()
    pack_dir = tmp_path / "data" / "x_kit" / "posts" / "en001"
    assert (pack_dir / "1_page_1.jpg").exists()
    assert not (pack_dir / "1_page_1.png").exists()
    assert (pack_dir / "4_follow_cta.png").exists()


def test_audit_global_script_rejects_formal_translationese_and_slang_bible_exists() -> None:
    """Overly polite textbook translationese (Sie/usted/pourriez-vous/敬請/하였습니다) must be caught by audit."""
    from wow_sloptoon.global_culture import CULTURE_PROFILES, audit_global_script

    slang_doc = PROJECT_ROOT / ".agents" / "skills" / "slopwow-produce" / "references" / "slang_bible.md"
    assert slang_doc.exists(), "Missing 6-country WoW slang bible in workspace skill"
    for code in GLOBAL_LOCALE_ORDER:
        assert len(CULTURE_PROFILES[code].community_slang) >= 8, f"[{code}] missing community_slang entries"
        assert CULTURE_PROFILES[code].avoid_formal_note, f"[{code}] missing avoid_formal_note"

    for loc, stiff_dlg in (
        ("de", "Entschuldigung, könnten Sie uns bitte porten?"),
        ("fr", "Pourriez-vous invoquer le groupe, s'il vous plaît ?"),
        ("es", "Disculpe, ¿podría usted invocar al grupo?"),
        ("zh", "請問您能否賜予我一些魔法水？"),
        ("ko", "파티장님께서 파티원을 추방하였습니다."),
    ):
        sc = EpisodeScript(
            episode_number=1,
            source_post_no="stiff01",
            source_title="Clean Title",
            source_url="",
            subtitle="Clean subtitle.",
            cuts=[
                ComicCut(cut_index=1, layout_slot="top", characters=["오크 전사"], speaker="오크 전사", dialogue=stiff_dlg, visual_prompt="Action pose on pure white."),
                ComicCut(cut_index=2, layout_slot="bottom", characters=["노움 도적"], speaker="노움 도적", dialogue="Ok!", visual_prompt="Reaction pose on pure white."),
                ComicCut(cut_index=3, layout_slot="top", characters=["오크 전사"], wordless=True, visual_prompt="Close-up on pure white."),
                ComicCut(cut_index=4, layout_slot="bottom", characters=["노움 도적"], speaker="노움 도적", dialogue="Done!", visual_prompt="Finale on pure white."),
            ],
        )
        rep = audit_global_script(sc, locale_code=loc)
        assert rep["passed"] is False, f"[{loc}] failed to block formal translationese: {stiff_dlg!r}"
        assert any("formal/translationese" in e for e in rep["errors"]), rep["errors"]


def test_ads_support_config_slots_and_ads_txt() -> None:
    """Ad slots must stay cleanly hidden when unconfigured and render valid AdSense/Sponsor/ads.txt when enabled."""
    from wow_sloptoon.ads_support import (
        AdsConfig,
        SponsorCardConfig,
        render_ad_slot_html,
        render_ads_head_tags,
        render_ads_txt,
    )

    off_cfg = AdsConfig()
    assert render_ads_head_tags(off_cfg) == ""
    assert render_ads_txt(off_cfg) is None
    off_slot = render_ad_slot_html("reader_bottom", off_cfg)
    assert "hidden" in off_slot and 'data-ad-slot="reader_bottom"' in off_slot

    ads_cfg = AdsConfig(
        provider="adsense",
        adsense_client="ca-pub-1234567890123456",
        slots={"reader_bottom": "9876543210"},
    )
    head = render_ads_head_tags(ads_cfg)
    assert "google-adsense-account" in head and "ca-pub-1234567890123456" in head
    assert render_ads_txt(ads_cfg) == "google.com, pub-1234567890123456, DIRECT, f08c47fec0942fa0\n"
    active_slot = render_ad_slot_html("reader_bottom", ads_cfg)
    assert "adsbygoogle" in active_slot and "9876543210" in active_slot and "hidden" not in active_slot

    sp_cfg = AdsConfig(
        provider="sponsor",
        sponsor=SponsorCardConfig(title="Azeroth Coffee", body="Fresh mana brew", cta="Visit", url="https://example.com"),
    )
    sp_slot = render_ad_slot_html("archive_bottom", sp_cfg)
    assert 'rel="sponsored noopener noreferrer"' in sp_slot and "Azeroth Coffee" in sp_slot


def test_x_publisher_weighted_length_and_idempotent_ledger(tmp_path: Path) -> None:
    """X post formatter must obey 280 weighted chars and ledger must prevent double-posting."""
    from wow_sloptoon.en_edition import EnEpisodeRecord, load_en_episodes
    from wow_sloptoon.x_publisher import (
        format_x_post_text,
        load_x_ledger,
        record_published_x_episode,
        x_weighted_length,
    )

    en_recs = load_en_episodes(PROJECT_ROOT / "data" / "en" / "episodes.json")
    for rec in en_recs:
        txt = format_x_post_text(rec)
        assert x_weighted_length(txt) <= 280, f"{rec.episode_id} exceeded 280 X chars: {x_weighted_length(txt)}"
        assert f"https://slopwow.github.io/en/episodes/{rec.episode_id}.html" in txt

    long_rec = EnEpisodeRecord(
        episode_id="en099",
        episode_number=99,
        title="An Extremely Long Episode Title That Tests Automatic Truncation Safely",
        subtitle="Subtitle",
        created_at="2026-12-08T00:00:00Z",
        cut_count=6,
        full_image_rel="data/en/episodes/en099/episode_full.jpg",
        thumb_image_rel="data/en/episodes/en099/thumb.jpg",
        x_hook=" ".join(["hilarious dungeon wipe story"] * 20),
    )
    trimmed = format_x_post_text(long_rec)
    assert x_weighted_length(trimmed) <= 280

    record_published_x_episode(
        tmp_path,
        "en099",
        "https://x.com/slopwowtoon/status/1234567890",
        episode_number=99,
        title=long_rec.title,
        method="test",
    )
    loaded = load_x_ledger(tmp_path)
    assert loaded["en099"]["tweet_url"] == "https://x.com/slopwowtoon/status/1234567890"
    assert loaded["en099"]["mode"] == "thread"


def test_x_publisher_vertical_scroll_thread_mode_and_api_chaining(tmp_path: Path, monkeypatch) -> None:
    """Default thread mode must build <=280-char vertical-scroll threads (no URL in Tweet 1) and chain API replies."""
    import httpx
    from wow_sloptoon.en_edition import load_en_episodes
    from wow_sloptoon.x_publisher import (
        build_x_post_payload,
        format_x_thread,
        post_via_x_api,
        resolve_x_thread_pages,
        x_weighted_length,
    )

    # Emoji weight check: "(1/3) 🧵👇" = 6 ASCII + 2 emojis * 2 = 10 weighted chars
    assert x_weighted_length("(1/3) 🧵👇") == 10
    assert x_weighted_length("https://slopwow.github.io/en/episodes/en026.html") == 23

    en_recs = load_en_episodes(PROJECT_ROOT / "data" / "en" / "episodes.json")
    assert len(en_recs) >= 26
    for rec in en_recs:
        pages = resolve_x_thread_pages(PROJECT_ROOT, rec)
        assert len(pages) >= 2, f"{rec.episode_id} expected >=2 comic pages"
        assert all("follow_cta" not in p.name.lower() for p in pages), f"{rec.episode_id} leaked CTA card into thread"
        thread = format_x_thread(rec, pages)
        assert len(thread) == len(pages)
        for item in thread:
            assert item.weighted_chars <= 280, f"{rec.episode_id} part {item.index} exceeded 280: {item.weighted_chars}"
            assert item.image_path is not None and item.image_path.exists()
        # Tweet 1 must have zero external links for X timeline reach
        assert "http://" not in thread[0].text and "https://" not in thread[0].text
        assert f"(1/{len(pages)})" in thread[0].text
        # Middle tweets stay ultra-clean
        for mid in thread[1:-1]:
            assert f"({mid.index}/{len(pages)})" in mid.text
            assert "https://" not in mid.text
        # Final tweet carries the canonical 6-language archive link + hashtags
        assert f"({len(pages)}/{len(pages)})" in thread[-1].text
        assert f"https://slopwow.github.io/en/episodes/{rec.episode_id}.html" in thread[-1].text
        assert "#WorldOfWarcraft" in thread[-1].text

    # Test 4-page episode numeric sorting & CTA exclusion
    fake_pack = tmp_path / "data" / "x_kit" / "posts" / "en026"
    fake_pack.mkdir(parents=True)
    for idx in (3, 1, 4, 2):
        (fake_pack / f"{idx}_page_{idx}.jpg").write_bytes(b"img")
    (fake_pack / "4_follow_cta.png").write_bytes(b"cta")
    ep26 = en_recs[-1]
    resolved_fake = resolve_x_thread_pages(tmp_path, ep26)
    assert [p.name for p in resolved_fake] == [
        "1_page_1.jpg",
        "2_page_2.jpg",
        "3_page_3.jpg",
        "4_page_4.jpg",
    ]

    # Mock Official X API thread chaining (upload 3 media + post 3 chained tweets)
    monkeypatch.setenv("X_API_KEY", "k")
    monkeypatch.setenv("X_API_SECRET", "s")
    monkeypatch.setenv("X_ACCESS_TOKEN", "t")
    monkeypatch.setenv("X_ACCESS_TOKEN_SECRET", "ts")

    payload = build_x_post_payload(PROJECT_ROOT, ep26, mode="thread")
    assert payload.mode == "thread"
    assert len(payload.thread_tweets) == len(payload.image_paths)

    media_calls = 0
    tweet_bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal media_calls
        if "media/upload.json" in str(request.url):
            media_calls += 1
            return httpx.Response(200, json={"media_id_string": f"m{media_calls}"})
        if str(request.url).endswith("/2/tweets"):
            body = json.loads(request.content.decode("utf-8"))
            tweet_bodies.append(body)
            return httpx.Response(201, json={"data": {"id": str(1000 + len(tweet_bodies))}})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_client:
        root_url = post_via_x_api(payload, client=mock_client)

    assert root_url == "https://x.com/slopwowtoon/status/1001"
    assert media_calls == len(payload.thread_tweets)
    assert len(tweet_bodies) == len(payload.thread_tweets)
    assert "reply" not in tweet_bodies[0]
    assert tweet_bodies[0]["media"] == {"media_ids": ["m1"]}
    for i in range(1, len(tweet_bodies)):
        assert tweet_bodies[i]["reply"] == {"in_reply_to_tweet_id": str(1000 + i)}
        assert tweet_bodies[i]["media"] == {"media_ids": [f"m{i + 1}"]}




