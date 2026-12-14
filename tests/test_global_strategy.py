"""Behavioral tests for Global Multi-Culture WoW Strategy:
- 6-culture registry & lean Original-Sloptoon-structured prompts (`global_culture.py`)
- Locale-aware `audit_global_script` across EN/DE/FR/ES/ZH/KO-Reddit (including real archive scripts)
- Multi-region community scout parsers, block isolation & Universal God-Story evaluator (`global_scout.py`)
- Overhauled lean visual-storytelling-first `artist.build_builtin_cut_brief`
- CLI `scout-global` command (`--from-json` & JSON output)
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from PIL import Image
import pytest

from wow_sloptoon import artist, cli
from wow_sloptoon.config import load_settings
from wow_sloptoon.global_culture import (
    CULTURE_PROFILES,
    GLOBAL_STORY_PRINCIPLES,
    audit_global_script,
    build_global_localization_prompt,
    build_global_story_prompt,
)
from wow_sloptoon.global_editions import GLOBAL_LOCALE_ORDER
from wow_sloptoon.global_scout import (
    SOURCE_BY_ID,
    GlobalCommunityPost,
    GlobalCommunityScout,
    evaluate_universal_story,
    from_gallery_post,
    load_posts_from_json,
    parse_discourse_topic_detail,
    parse_discourse_topic_list,
    parse_ptt_board_list,
    parse_ptt_post_detail,
    parse_reddit_atom,
    parse_reddit_listing,
    rank_global_stories,
)
from wow_sloptoon.models import ComicCut, EpisodeScript, GalleryPost, ItemTooltipSpec

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _make_sample_script(
    *,
    dialogue: str = "Hold up! Turn around,\nI can't jump while watched!",
    visual_prompt: str = "Low-angle wide gag shot: Orc Warrior freezes before a tiny knee-high dungeon wall looming like Everest.",
    characters: list[str] | None = None,
    speaker: str = "오크 전사",
    subtitle: str = "A proud tank halts the group before a knee-high skip.",
) -> EpisodeScript:
    chars = characters or ["오크 전사", "나이트엘프 사제"]
    return EpisodeScript(
        episode_number=13,
        source_post_no="global013",
        source_title="Turn Around, I Can't Jump If You Watch",
        source_url="https://example.com/story",
        subtitle=subtitle,
        cuts=[
            ComicCut(
                cut_index=1,
                aspect_ratio="4:3",
                layout_slot="top",
                characters=chars,
                speaker=speaker,
                dialogue=dialogue,
                visual_prompt=visual_prompt,
                tail_target="left",
            ),
            ComicCut(
                cut_index=2,
                aspect_ratio="16:9",
                layout_slot="bottom",
                characters=["나이트엘프 사제", "노움 도적"],
                speaker="나이트엘프 사제",
                dialogue="Secret aggro mechanic?\nTurning around now!",
                visual_prompt="Back-view comedic staging: Priest and Rogue literally turn their backs to face the opposite wall.",
                tail_target="left",
            ),
            ComicCut(
                cut_index=3,
                aspect_ratio="4:3",
                layout_slot="top",
                characters=["오크 전사"],
                wordless=True,
                visual_prompt="Tight bust-up close-up of Orc Warrior furiously failing jump #7 with red cheeks and sweat.",
                tail_target="center",
            ),
            ComicCut(
                cut_index=4,
                aspect_ratio="16:9",
                layout_slot="bottom",
                characters=["오크 전사", "노움 도적"],
                speaker="오크 전사",
                dialogue="Ahem. Look now.\nFollow my pro skip.",
                visual_prompt="Smug high-angle shot of Orc Warrior perched atop the knee-high brick while Rogue deadpans below.",
                tail_target="left",
            ),
        ],
    )


def test_culture_profiles_align_with_global_locale_order_and_keep_prompts_lean() -> None:
    assert set(CULTURE_PROFILES.keys()) == set(GLOBAL_LOCALE_ORDER)
    assert len(GLOBAL_STORY_PRINCIPLES) < 1500

    story_prompt = build_global_story_prompt(
        title="Tank asked everyone to turn around before a dungeon wall skip",
        body='Before the skip our tank typed "everyone turn around, I literally cannot jump if people watch."',
        community="r/classicwow",
        source_lang="en",
        comments=["Happens to me every Wailing Caverns jump too"],
        episode_number=13,
        source_id="reddit_classicwow:wallskip",
        target_lang="en",
    )
    assert len(story_prompt) < 3500
    assert "Boomerang" in story_prompt
    assert "Visual Metaphor" in story_prompt
    assert "wordless=True" in story_prompt
    assert "item_tooltip" in story_prompt
    for bad in ("3-to-3.5", "sleek", "plush imp"):
        assert bad not in story_prompt.lower()

    loc_prompt = build_global_localization_prompt(_make_sample_script())
    for code in GLOBAL_LOCALE_ORDER:
        assert f"`{code}`" in loc_prompt
    assert "Transcreate, Don't Translate" in loc_prompt
    assert "繁體中文" in loc_prompt

    with pytest.raises(ValueError, match="Unsupported target_lang"):
        build_global_story_prompt(title="x", body="y", community="z", target_lang="xx")
    with pytest.raises(ValueError, match="Unsupported target locale"):
        build_global_localization_prompt(_make_sample_script(), target_locales=["xx"])


def test_audit_global_script_passes_real_en_archive_and_catches_multilingual_flaws() -> None:
    # 1. All existing English archive scripts (`data/en/episodes/en*/script.json`) pass locale-aware audit
    en_eps_dir = PROJECT_ROOT / "data" / "en" / "episodes"
    script_files = sorted(en_eps_dir.glob("en*/script.json"))
    assert len(script_files) >= 8
    for sf in script_files:
        sc = EpisodeScript.model_validate_json(sf.read_text(encoding="utf-8"))
        rep = audit_global_script(sc, locale_code="en")
        assert rep["passed"] is True, f"{sf.parent.name} failed global audit: {rep['errors']}"

    # 2. Natural localized bubble lengths pass across all 6 script systems
    localized_lines = {
        "en": "Hold up! Before we do this\nwall skip, everyone turn around.",
        "de": "Nein... ich schaffe diesen Sprung\neinfach nicht, wenn wer zuguckt!",
        "fr": "Tu es DÉMONISTE ! Tu as littéralement\nRespiration interminable dans ton livre !",
        "es": "¡Alto! Antes de saltar este muro,\ndaos todos la vuelta un segundo.",
        "zh": "不是啦…有人盯著看的時候，\n我真的死都跳不上去！",
        "ko_reddit": "아뇨… 남들이 쳐다보면\n진짜 이 점프를 못 뛰겠어서요!",
    }
    for code, line in localized_lines.items():
        base = _make_sample_script(dialogue=line)
        # Keep other dialogue cuts short enough for CJK/Hangul budgets
        patched_cuts = [base.cuts[0]] + [
            c.model_copy(update={"dialogue": "OK!"}) if not c.wordless else c for c in base.cuts[1:]
        ]
        rep = audit_global_script(base.model_copy(update={"cuts": patched_cuts}), locale_code=code)
        assert rep["passed"] is True, f"[{code}] failed: {rep['errors']}"

    # 3. Real failure modes caught cleanly
    leak_handle = _make_sample_script(dialogue="Hey u/ShadowSlayer99,\nwhy did you pull?")
    r_handle = audit_global_script(leak_handle, locale_code="en")
    assert r_handle["passed"] is False and r_handle["checks"]["anonymity_ok"] is False

    leak_meta = _make_sample_script(dialogue="Bro this belongs on\nr/classicwow for upvotes!")
    r_meta = audit_global_script(leak_meta, locale_code="en")
    assert r_meta["passed"] is False and r_meta["checks"]["anonymity_ok"] is False

    leak_dc = _make_sample_script(dialogue="포에버갤 개념글 각이네!")
    r_dc = audit_global_script(leak_dc, locale_code="en")
    assert r_dc["passed"] is False and r_dc["checks"]["anonymity_ok"] is False

    bloated_zh = _make_sample_script(dialogue="這句話真的超級無敵長到已經完全超出繁體中文漫畫氣泡的合理字數上限而且還在一直講廢話不肯停下來")
    r_zh = audit_global_script(bloated_zh, locale_code="zh")
    assert r_zh["passed"] is False and r_zh["checks"]["dialogue_ok"] is False

    imp_conflict = _make_sample_script(
        characters=["인간 흑마법사", "오크 전사"],
        speaker="인간 흑마법사",
        dialogue="My red imp pulled it!",
        visual_prompt="Human Warlock holding a tiny red imp beside her Voidwalker.",
    )
    r_imp = audit_global_script(imp_conflict, locale_code="en")
    assert r_imp["passed"] is False and r_imp["checks"]["no_canon_conflict"] is False

    # Single stiff cut warns; majority stiff cuts fail both visual_clarity_ok and overall passed
    one_stiff = list(_make_sample_script().cuts)
    one_stiff[0] = one_stiff[0].model_copy(
        update={"visual_prompt": "Two characters standing side-by-side facing straight forward."}
    )
    r_one_stiff = audit_global_script(_make_sample_script().model_copy(update={"cuts": one_stiff}), locale_code="en")
    assert r_one_stiff["passed"] is True and r_one_stiff["checks"]["visual_clarity_ok"] is True
    assert any("Stiff standing pose" in w for w in r_one_stiff["warnings"])

    stiff_cuts = [
        c.model_copy(update={"visual_prompt": "Two characters standing side-by-side facing straight forward."})
        for c in _make_sample_script().cuts
    ]
    r_stiff = audit_global_script(_make_sample_script().model_copy(update={"cuts": stiff_cuts}), locale_code="en")
    assert r_stiff["passed"] is False and r_stiff["checks"]["visual_clarity_ok"] is False
    assert any("Stiff standing pose" in e for e in r_stiff["errors"])

    # Tooltip anonymity leak & mismatched speaker warning
    tip_leak_cuts = list(_make_sample_script().cuts)
    tip_leak_cuts[0] = tip_leak_cuts[0].model_copy(
        update={
            "speaker": "드워프 사냥꾼",  # not in cut.characters
            "item_tooltip": ItemTooltipSpec(item_name="u/SecretHandle's Loot", quality="rare"),
        }
    )
    r_tip = audit_global_script(_make_sample_script().model_copy(update={"cuts": tip_leak_cuts}), locale_code="en")
    assert r_tip["passed"] is False and r_tip["checks"]["anonymity_ok"] is False
    assert any("is not in cut.characters" in w for w in r_tip["warnings"])

    with pytest.raises(ValueError, match="Unsupported locale_code"):
        audit_global_script(_make_sample_script(), locale_code="jp")


def test_universal_story_evaluator_separates_god_stories_from_rants_across_all_six_cultures() -> None:
    god_stories = [
        GlobalCommunityPost(
            source_id="en:1", community="r/classicwow", culture_code="en", source_lang="en",
            title="Our tank asked everyone to turn around before a dungeon wall skip",
            body='Right before the ledge our tank typed "everyone turn around, I literally cannot make this jump if people watch." Turns out after 20 seconds of hopping noises she finally made it haha.',
            likes=850, comments_count=120,
        ),
        GlobalCommunityPost(
            source_id="de:1", community="Blizzard EU-DE Forums", culture_code="de", source_lang="de",
            title="Unser Tank in der Instanz und der legendäre Unterstadt-Aufzug!",
            body='Unser Tank lachte über einen Toten am Aufzug. Plötzlich ging die Tür zu und er fiel selbst runter. "Hat es wehgetan?" "Nur meiner Seele" haha.',
            likes=42, comments_count=18,
        ),
        GlobalCommunityPost(
            source_id="fr:1", community="Blizzard EU-FR Forums", culture_code="fr", source_lang="fr",
            title="Les Fakes drood tank on vous voit !",
            body='En donjon le drood spé chat tag tank sans aucun talent de tanking et dit "ça passe toujours !" Oui ça passe parce que le heal sue à grosses gouttes mdr.',
            likes=55, comments_count=24,
        ),
        GlobalCommunityPost(
            source_id="es:1", community="Blizzard EU-ES Forums", culture_code="es", source_lang="es",
            title="El tanque tiró Necesidad por todo el botín verde de la mazmorra jaja",
            body='Entramos en mazmorra y el tanque dijo "todo el botín verde es impuesto del tanque". De repente el sanador usó Piedra de hogar y nos dejó tirados.',
            likes=38, comments_count=19,
        ),
        GlobalCommunityPost(
            source_id="zh:1", community="PTT WOW", culture_code="zh", source_lang="zh",
            title="[心得] 副本全需獵人看到 +22 治療法杖秒按需求笑死",
            body="開王前野團獵人說「我只骰獵人升級裝」，結果噴了 +22 治療法杖秒按需求骰到 99，補師問幹嘛需求居然回說「這是治療寵物畢業裝」全隊傻眼。",
            likes=92, comments_count=45,
        ),
        GlobalCommunityPost(
            source_id="ko:1", community="DCInside wowforever", culture_code="ko_reddit", source_lang="ko",
            title="던전 탱커가 잡템도 탱 차비라고 힐러 추방한 실화 ㅋㅋ",
            body='인던에서 녹템 떴길래 힐러가 차비 눌렀더니 탱커가 "잡템은 원래 탱 차비"라며 바로 추방함 ㅋㅋ 알고 보니 귀한 힐러 쫓아내고 30분째 구인 중.',
            likes=75, comments_count=33,
        ),
    ]
    for post in god_stories:
        ev = evaluate_universal_story(post)
        assert ev.verdict in ("GOD_STORY", "STRONG"), f"{post.source_id} scored {ev}"
        assert len(ev.universal_themes) >= 2
        assert ev.disqualifiers == []

    anti_stories = [
        GlobalCommunityPost(
            source_id="bad:1", community="Blizzard US-EN Forums", culture_code="en", source_lang="en",
            title="Revert the Stamina and Damage hotfix nerf now!",
            body="Blizzard balance tuning is awful, please revert the class tuning patch notes.",
            likes=400, comments_count=200,
        ),
        GlobalCommunityPost(
            source_id="bad:2", community="Blizzard KR Forums", culture_code="ko_reddit", source_lang="ko",
            title="와우 결제 오류로 통장에서 19,800원 환불 요청합니다",
            body="결제 오류가 나서 고객센터 문의 올립니다.",
            likes=50, comments_count=12,
        ),
        GlobalCommunityPost(
            source_id="bad:3", community="PTT WOW", culture_code="zh", source_lang="zh",
            title="[徵人] 部落 3 天團招募穩定輸出與補師備戰團本",
            body="公會招生，時間每週四五六晚上。",
            likes=15, comments_count=4,
        ),
        GlobalCommunityPost(
            source_id="bad:4", community="Blizzard EU-ES Forums", culture_code="es", source_lang="es",
            title="Holly Longdale and Ion Hazzikostas discussion",
            body="Corporate management changes at Microsoft Activision.",
            likes=120, comments_count=80,
        ),
        GlobalCommunityPost(
            source_id="bad:5", community="r/wow", culture_code="en", source_lang="en",
            title="lol nice",
            body="",
            likes=20, comments_count=3,
        ),
        # Live-discovered adversarial cases: CJK-adjacent ASCII 'bug', unaccented Spanish 'suscripcion', title 'Patch'
        GlobalCommunityPost(
            source_id="bad:6", community="Blizzard TW-ZH Forums", culture_code="zh", source_lang="zh",
            title="無法正確的進入職業大廳.....是不是bug了？",
            body="剛剛卡在傳送門進不去是不是bug了",
            likes=10, comments_count=5,
        ),
        GlobalCommunityPost(
            source_id="bad:7", community="Blizzard LATAM-ES Forums", culture_code="es", source_lang="es",
            title="No se procesa mi pago de suscripcion",
            body="Es la primera vez que intento pagar y no pasa la tarjeta.",
            likes=4, comments_count=1,
        ),
        GlobalCommunityPost(
            source_id="bad:8", community="Blizzard EU-DE Forums", culture_code="de", source_lang="de",
            title="Neuer Patch - PvP Server meiden",
            body="Nach dem neuen Patch ist mein Heiler zu schwach.",
            likes=61, comments_count=22,
        ),
        GlobalCommunityPost(
            source_id="bad:9", community="r/wowhardcore", culture_code="en", source_lang="en",
            title="Drowned at level 52 on Hardcore Warlock",
            body="We go agane on a new 1-life character.",
            likes=450, comments_count=90,
        ),
        GlobalCommunityPost(
            source_id="bad:10", community="PTT WOW", culture_code="zh", source_lang="zh",
            title="[閒聊] 專家模式 52 級術士淹死了",
            body="專家服只好重練 1 級。",
            likes=80, comments_count=30,
        ),
    ]
    for bad in anti_stories:
        ev = evaluate_universal_story(bad)
        assert ev.verdict == "SKIP", f"Noise post {bad.source_id} was not skipped: {ev}"

    # Boundary validation on unknown source_ids / cultures
    scout = GlobalCommunityScout()
    with pytest.raises(ValueError, match="Unknown source_id"):
        scout.scout_sources(source_ids=["does_not_exist"])
    with pytest.raises(ValueError, match="Unknown culture"):
        scout.scout_sources(cultures=["xx"])


def test_global_scout_parsers_block_isolation_and_cli_json_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. Discourse list + detail parser
    de_src = SOURCE_BY_ID["blizz_eu_de"]
    discourse_list = {
        "topic_list": {
            "topics": [
                {"id": 1, "title": "Pinned Notice", "pinned": True, "like_count": 99},
                {
                    "id": 101,
                    "title": "Unser Tank fiel am Unterstadt-Aufzug runter haha!",
                    "slug": "unterstadt-aufzug",
                    "like_count": 32,
                    "reply_count": 14,
                    "views": 600,
                },
                {
                    "id": 102,
                    "title": "Nerf hotfix balance patch notes complaint",
                    "slug": "nerf-rant",
                    "like_count": 120,
                    "reply_count": 50,
                    "views": 2000,
                },
            ]
        }
    }
    discourse_detail = {
        "title": "Unser Tank fiel am Unterstadt-Aufzug runter haha!",
        "post_stream": {
            "posts": [
                {"cooked": "<script>bad()</script><p>Unser Tank lachte über alle Toten am Aufzug in der Instanz. Plötzlich ging die Tür zu und er starb beim Sturz!</p>"},
                {"cooked": '<blockquote class="quote">quoted</blockquote><p>Klassischer Unterstadt-Aufzugsboss!</p>'},
            ]
        },
    }
    parsed_de = parse_discourse_topic_list(discourse_list, de_src)
    assert [p.source_id for p in parsed_de] == ["blizz_eu_de:101", "blizz_eu_de:102"]
    enriched_de = parse_discourse_topic_detail(discourse_detail, parsed_de[0])
    assert "bad()" not in enriched_de.body
    assert "Aufzug" in enriched_de.body
    assert enriched_de.comments == ["Klassischer Unterstadt-Aufzugsboss!"]

    # 2. PTT HTML list + detail parser
    ptt_src = SOURCE_BY_ID["ptt_wow_zh"]
    ptt_list_html = """
    <div class="r-ent"><div class="nrec">10</div><div class="title"><a href="/bbs/WOW/M.1.A.html">[公告] 板規</a></div></div>
    <div class="r-ent"><div class="nrec">5</div><div class="title"><a href="/bbs/WOW/M.2.A.html">[徵人] 招募坦克</a></div></div>
    <div class="r-ent"><div class="nrec">爆</div><div class="title"><a href="/bbs/WOW/M.3.A.html">[閒聊] 副本全需獵人骰走補師法杖笑死</a></div></div>
    """
    ptt_detail_html = """
    <div id="main-content">
      <div class="article-metaline"><span>作者</span></div>
      打副本噴了治療法杖，結果獵人秒按需求說這是治療寵物畢業裝，全野團補師跟坦克當場傻眼。
      --
      ※ 發信站: 批踢踢實業坊
      <div class="push"><span class="push-content">: 所有武器都是獵人武器笑死</span></div>
    </div>
    """
    ptt_posts = parse_ptt_board_list(ptt_list_html, ptt_src)
    assert len(ptt_posts) == 1
    assert ptt_posts[0].likes == 100
    ptt_full = parse_ptt_post_detail(ptt_detail_html, ptt_posts[0])
    assert "治療法杖" in ptt_full.body
    assert "發信站" not in ptt_full.body
    assert ptt_full.comments == ["所有武器都是獵人武器笑死"]

    # 3. Reddit JSON + Atom XML parsers + invalid XML error
    reddit_src = SOURCE_BY_ID["reddit_classicwow"]
    reddit_payload = {
        "data": {
            "children": [
                {"data": {"id": "stick1", "title": "Weekly FAQ", "stickied": True}},
                {
                    "data": {
                        "id": "abc123",
                        "subreddit": "classicwow",
                        "title": "Hunter rolled Need on our +22 Healing dungeon staff",
                        "selftext": 'Right before the boss our Hunter swore "I only roll Need on real Hunter upgrades." Then she rolled 99 Need on the healer staff for her Mend Pet set!',
                        "permalink": "/r/classicwow/comments/abc123/hunter_weapon/",
                        "ups": 1400,
                        "num_comments": 210,
                    }
                },
            ]
        }
    }
    r_posts = parse_reddit_listing(reddit_payload, reddit_src)
    assert len(r_posts) == 1 and r_posts[0].source_id == "reddit_classicwow:abc123"

    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>t3_xyz99</id>
        <title>Ninja looted a green drop in Deadmines!</title>
        <link href="https://www.reddit.com/r/classicwow/comments/xyz99/" />
        <content type="html">&lt;p&gt;Tank rolled Need on cloth in Deadmines and hearthed out!&lt;/p&gt;</content>
        <updated>2026-12-07T00:00:00Z</updated>
      </entry>
    </feed>"""
    atom_posts = parse_reddit_atom(atom_xml, reddit_src)
    assert len(atom_posts) == 1 and "Deadmines" in atom_posts[0].body
    with pytest.raises(ValueError, match="Invalid Atom XML"):
        parse_reddit_atom("<not-valid-xml", reddit_src)

    # 4. GalleryPost bridge
    gp = GalleryPost(
        post_no="97101",
        title="던전 탱커 묵언수행하다가 막넴에서 전멸한 썰 ㅋㅋ",
        url="https://gall.dcinside.com/mgallery/board/view/?id=wowforever&no=97101",
        author="익명",
        date_str="2026-11-21",
        recommends=76,
        comments_count=61,
        body='3시간 동안 말 없던 탱커가 힐러 마나 0%일 때 갑자기 보스 풀링함 ㅋㅋ',
    )
    bridged = from_gallery_post(gp)
    assert bridged.source_id == "dc_wowforever:97101"
    assert evaluate_universal_story(bridged).verdict in ("GOD_STORY", "STRONG")

    # 5. Multi-source scout isolates HTTP 403 block on Reddit while returning DE + PTT stories
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "reddit.com" in url:
            return httpx.Response(403, text="Forbidden")
        if "eu.forums.blizzard.com/de/wow/top.json" in url:
            return httpx.Response(200, json=discourse_list)
        if "eu.forums.blizzard.com/de/wow/t/101.json" in url:
            return httpx.Response(200, json=discourse_detail)
        if "ptt.cc/bbs/WOW/index.html" in url:
            return httpx.Response(200, text=ptt_list_html)
        if "ptt.cc/bbs/WOW/M.3.A.html" in url:
            return httpx.Response(200, text=ptt_detail_html)
        return httpx.Response(404, text="not found")

    scout = GlobalCommunityScout(client=httpx.Client(transport=httpx.MockTransport(handler)))
    report = scout.scout_sources(source_ids=["reddit_classicwow", "blizz_eu_de", "ptt_wow_zh"])
    assert "reddit_classicwow" in report.blocked_sources
    assert set(report.scanned_sources) == {"blizz_eu_de", "ptt_wow_zh"}
    ids = [c.post.source_id for c in report.candidates]
    assert "blizz_eu_de:101" in ids
    assert "ptt_wow_zh:M.3.A" in ids
    assert "blizz_eu_de:102" not in ids  # nerf/hotfix rant filtered out

    # 6. Offline JSON loading + CLI `scout-global --from-json --json`
    snap_path = tmp_path / "reddit_snapshot.json"
    snap_path.write_text(json.dumps(reddit_payload), encoding="utf-8")
    loaded = load_posts_from_json(snap_path)
    assert len(loaded) == 1
    assert rank_global_stories(loaded)[0].evaluation.verdict == "GOD_STORY"

    (tmp_path / "pyproject.toml").write_text('[project]\nname = "sloptoon-test"\n', encoding="utf-8")
    capsys.readouterr()
    rc = cli.main(["--project-root", str(tmp_path), "scout-global", "--from-json", str(snap_path), "--json"])
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert len(cli_out["candidates"]) == 1
    assert cli_out["candidates"][0]["evaluation"]["verdict"] == "GOD_STORY"


def test_overhauled_lean_artist_brief_drops_fullbody_shackle_and_costume_bloat(tmp_path: Path) -> None:
    settings = load_settings(PROJECT_ROOT)
    ref2 = tmp_path / "ref2.jpg"
    Image.new("RGB", (120, 80), (255, 255, 255)).save(ref2, format="JPEG")

    plain_cut = ComicCut(
        cut_index=2,
        aspect_ratio="16:9",
        layout_slot="bottom",
        characters=["나이트엘프 사제", "노움 도적"],
        speaker="나이트엘프 사제",
        dialogue="Turning around now!",
        wordless=False,
        tail_target="left",
        visual_prompt="Back-view comedic gag: Night Elf Priest and Gnome Rogue turn completely away facing the opposite dungeon wall.",
    )
    brief_plain, refs = artist.build_builtin_cut_brief(plain_cut, "en013", ref2, settings=settings)
    assert len(refs) == 3
    assert len(brief_plain) < 1450, f"Lean brief still bloated: {len(brief_plain)} chars"
    assert "Full-body (62-66% height)" not in brief_plain
    assert "NEVER copy Ref 2's standing pose" in brief_plain
    assert "Night Elf Priest" in brief_plain
    assert "PROPS:" not in brief_plain  # zero boilerplate when no tricky prop is triggered

    # Triggered tricky prop (mail armor + loot die) injects ONLY relevant prop guidance
    prop_cut = plain_cut.model_copy(
        update={
            "characters": ["언데드 성기사", "드워프 사냥꾼"],
            "visual_prompt": "Low-angle clash over a silver mail belt and 6-sided loot die.",
        }
    )
    brief_prop, _ = artist.build_builtin_cut_brief(prop_cut, "en014", ref2, settings=settings)
    assert "PROPS:" in brief_prop
    assert "ring-mesh" in brief_prop
    assert "dot pips" in brief_prop
    assert "smooth beardless girl chin" in brief_prop
    assert "Baby Bear" in brief_prop


def test_artist_prop_word_boundaries_and_top_slot_tooltip_clearance(tmp_path: Path) -> None:
    """Substring prop false positives (troll/roll, underwater/water, hoodie/die, golden/gold, campaign/camp)
    must NOT inject unrelated props, and top-slot cuts with `item_tooltip` must reserve corner clearance.
    """
    settings = load_settings(PROJECT_ROOT)
    ref2 = tmp_path / "ref2.jpg"
    Image.new("RGB", (120, 80), (255, 255, 255)).save(ref2, format="JPEG")

    false_positive_cuts = [
        (["트롤 주술사"], "Troll Shaman laughing loudly on pure #FFFFFF."),
        (["인간 흑마법사"], "Human Warlock swimming underwater toward a sunken chest."),
        (["나이트엘프 사제"], "Night Elf Priest smiling in her hoodie holding a golden cross staff."),
        (["노움 도적"], "Gnome Rogue sneaking through a quiet campaign corridor."),
    ]
    for chars, vp in false_positive_cuts:
        assert artist._build_targeted_prop_hint(vp, chars) == "", f"False positive prop hint for {vp!r}"

    top_tooltip_cut = ComicCut(
        cut_index=3,
        aspect_ratio="4:3",
        layout_slot="top",
        characters=["오크 전사"],
        speaker="오크 전사",
        dialogue="Hold on!",
        wordless=False,
        tail_target="left",
        visual_prompt="Low-angle shot of Orc Warrior sweating before a knee-high dungeon wall.",
        item_tooltip=ItemTooltipSpec(item_name="Dungeon Wall Skip", preferred_corner="top_right"),
    )
    brief_top, _ = artist.build_builtin_cut_brief(top_tooltip_cut, "en013", ref2, settings=settings)
    prompt_top = artist.build_cut_image_prompt(top_tooltip_cut)
    assert "top-right corner open #FFFFFF for tooltip" in brief_top
    assert "top-right corner open #FFFFFF for tooltip" in prompt_top


def test_audit_global_script_multilingual_edge_cases_and_pipeline_wiring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify multilingual dual-speaker/Imp/meta/slot catches, mixed CJK+EN width, and real wiring
    in `global_editions.compose_multilingual_episode`, `writer.generate_global_episode_script`, and `cli`.
    """
    from types import SimpleNamespace
    from wow_sloptoon import global_editions, writer
    from PIL import ImageDraw

    # 1. Multilingual dual-speaker hacks (ZH full-width colon, FR accents, EN multi-word, line-prefix)
    for loc, bad_dlg in (
        ("zh", "別看了！（薩滿：哈哈笑死）"),
        ("fr", "Stop ! (Démoniste : jamais !)"),
        ("en", "Stop! (Orc Warrior: nope!)"),
        ("en", "Tank: turn around\nPriest: ok!"),
    ):
        sc = _make_sample_script(dialogue=bad_dlg)
        rep = audit_global_script(sc, locale_code=loc)
        assert rep["passed"] is False and rep["checks"]["dialogue_ok"] is False, f"Missed dual speaker: {bad_dlg!r}"

    # Numeric timestamp and mixed ZH+EN WoW spell names remain valid
    assert audit_global_script(_make_sample_script(dialogue="Logged at (20:06) sharp!"), locale_code="en")["passed"]
    zh_mixed = _make_sample_script(dialogue="妳是術士耶！技能書裡有 Unending Breath 啊！")
    zh_mixed_cuts = [zh_mixed.cuts[0]] + [
        c.model_copy(update={"dialogue": "好！"}) if not c.wordless else c for c in zh_mixed.cuts[1:]
    ]
    assert audit_global_script(zh_mixed.model_copy(update={"cuts": zh_mixed_cuts}), locale_code="zh")["passed"]

    # 2. Title/subtitle meta leaks, ko_reddit DC/Inven leaks, tooltip slot_left leaks, multilingual Imps
    assert not audit_global_script(_make_sample_script().model_copy(update={"source_title": "Top r/classicwow post"}), locale_code="en")["passed"]
    assert not audit_global_script(_make_sample_script(dialogue="포에버갤 개념글 인벤 가자!"), locale_code="ko_reddit")["passed"]

    tip_slot_cuts = list(_make_sample_script().cuts)
    tip_slot_cuts[0] = tip_slot_cuts[0].model_copy(
        update={"item_tooltip": ItemTooltipSpec(item_name="Loot", slot_left="u/LeakHandle")}
    )
    assert not audit_global_script(_make_sample_script().model_copy(update={"cuts": tip_slot_cuts}), locale_code="en")["passed"]

    for loc, imp_dlg in (
        ("zh", "我的小鬼又引怪了！"),
        ("de", "Mein Wichtel hat gepullt!"),
        ("fr", "Mon diablotin a pull !"),
        ("es", "¡Mi diablillo pulleó!"),
    ):
        sc = _make_sample_script(
            characters=["인간 흑마법사", "오크 전사"],
            speaker="인간 흑마법사",
            dialogue=imp_dlg,
        )
        rep = audit_global_script(sc, locale_code=loc)
        assert rep["passed"] is False and rep["checks"]["no_canon_conflict"] is False

    # 3. `global_editions.compose_multilingual_episode` blocks leaking scripts BEFORE composing
    raw_img = tmp_path / "cut_01.png"
    im = Image.new("RGB", (600, 450), (255, 255, 255))
    ImageDraw.Draw(im).ellipse([220, 180, 380, 380], fill=(120, 180, 220), outline=(20, 20, 20), width=3)
    im.save(raw_img)
    leaking = _make_sample_script(dialogue="Blame u/RealPlayer99 for that wipe!")
    with pytest.raises(ValueError, match="global script audit failed before compose"):
        global_editions.compose_multilingual_episode(
            {1: raw_img, 2: raw_img, 3: raw_img, 4: raw_img},
            {"en": leaking},
            project_root=tmp_path,
            story_key="leak_test",
            created_at="2026-12-07T09:00:00Z",
            allow_partial=True,
        )

    # 4. `writer.generate_global_episode_script` enforces paid API lock AND auto-retries via `audit_global_script`
    monkeypatch.delenv("SLOPTOON_ALLOW_PAID_API", raising=False)
    sample_gpost = GlobalCommunityPost(
        source_id="blizz_eu_de:340356",
        community="Blizzard EU-DE Forums",
        culture_code="de",
        source_lang="de",
        title="Ich Würfel auf alles",
        body="Hunter rolled Need on healer staff in dungeon!",
    )
    with pytest.raises(RuntimeError, match="SLOPTOON_ALLOW_PAID_API=1"):
        writer.generate_global_episode_script(sample_gpost, episode_number=1, target_lang="de")

    good_de = _make_sample_script(dialogue="Bedarf auf alles!\nIch kann es ja tragen!")
    bad_de = _make_sample_script(dialogue="Hey u/BadLootNinja, why did you roll Need?!")
    calls: list[dict[str, object]] = []
    responses = [bad_de.model_dump_json(), good_de.model_dump_json()]

    class FakeGlobalInteractions:
        def create(self, **kwargs: object) -> object:
            calls.append(dict(kwargs))
            return SimpleNamespace(output_text=responses[len(calls) - 1])

    generated = writer.generate_global_episode_script(
        sample_gpost,
        episode_number=1,
        target_lang="de",
        client=SimpleNamespace(interactions=FakeGlobalInteractions()),
        max_retries=2,
    )
    assert len(calls) == 2
    assert "Boomerang" in str(calls[0]["input"])
    assert "failed global audit" in str(calls[1]["input"])
    assert audit_global_script(generated, locale_code="de")["passed"] is True

    # 5. CLI `generate --from-script <path> --locale fr --dry-run` validates global scripts
    fr_ok = tmp_path / "fr_ok.json"
    fr_ok.write_text(_make_sample_script(dialogue="Tournez-vous tous !").model_dump_json(), encoding="utf-8")
    assert cli.main(["generate", "--from-script", str(fr_ok), "--locale", "fr", "--dry-run"]) == 0
    fr_bad = tmp_path / "fr_bad.json"
    fr_bad.write_text(_make_sample_script(dialogue="Stop ! (Démoniste : jamais !)").model_dump_json(), encoding="utf-8")
    assert cli.main(["generate", "--from-script", str(fr_bad), "--locale", "fr", "--dry-run"]) == 1


def test_global_scout_anti_bypass_staff_filter_ptt_and_reddit_thread_json(tmp_path: Path) -> None:
    """Verify 2-theme rant exploit, Discourse staff filter, PTT footer/push/over18, CJK title units,
    and browser-exported Reddit single-thread JSON `[post_listing, comments_listing]`.
    """
    from wow_sloptoon.global_scout import CommunityAccessBlockedError, _check_response_not_blocked

    # 1. Multi-theme body rant MUST NOT bypass disqualifiers
    rant_exploit = GlobalCommunityPost(
        source_id="en:exploit",
        community="Blizzard US-EN Forums",
        culture_code="en",
        source_lang="en",
        title="My honest thoughts on Season 2 right now",
        body=(
            "My tank got nerfed in dungeons after the latest hotfix patch. "
            "Blizzard devs killed WoW, canceling my subscription and demanding a refund! "
            "Also our raid team is recruiting healers haha."
        ),
        likes=80,
        comments_count=45,
    )
    ev_exploit = evaluate_universal_story(rant_exploit)
    assert ev_exploit.verdict == "SKIP"
    assert {"billing_support_ban", "recruitment_trade", "corporate_dev_drama"}.issubset(set(ev_exploit.disqualifiers))

    # 2. Live-discovered noise patterns: Blz error code, TW 50G ban question, FR class-rework wishlist
    for noise in (
        GlobalCommunityPost(
            source_id="kr:blz", community="Blizzard KR Forums", culture_code="ko_reddit", source_lang="ko",
            title="Blz5190001 접속불가", body="처음에 배틀넷 재설치하고 방화벽 껐는데 안됨.", likes=0, comments_count=0,
        ),
        GlobalCommunityPost(
            source_id="tw:50g", community="Blizzard TW-ZH Forums", culture_code="zh", source_lang="zh",
            title="永恆中我如果借我朋友50G", body="常常組隊打副本，借50G會不會造成金幣交易異常被封鎖?", likes=0, comments_count=1,
        ),
        GlobalCommunityPost(
            source_id="fr:evoker", community="Blizzard EU-FR Forums", culture_code="fr", source_lang="fr",
            title="Pourquoi l'Évocateur Augmentation devrait devenir une spé tank",
            body="Dans les donjons il manque des tanks. Rework complet svp.", likes=11, comments_count=10,
        ),
    ):
        assert evaluate_universal_story(noise).verdict == "SKIP", f"Noise leaked: {noise.source_id}"

    # 3. Discourse staff/blue/mod OP posts filtered at parser boundary
    kr_src = SOURCE_BY_ID["blizz_kr_ko"]
    staff_payload = {
        "users": [
            {"id": 1, "username": "BlizzardEntertainment", "moderator": True, "primary_group_name": "api_users"},
            {"id": 2, "username": "PlayerOne", "moderator": False},
        ],
        "topic_list": {
            "topics": [
                {"id": 10, "title": "드롭스 이벤트 안내", "posters": [{"user_id": 1}], "like_count": 0},
                {"id": 11, "title": "던전 탱커 실화 ㅋㅋ", "posters": [{"user_id": 2}], "like_count": 15},
            ]
        },
    }
    parsed_kr = parse_discourse_topic_list(staff_payload, kr_src)
    assert [p.source_id for p in parsed_kr] == ["blizz_kr_ko:11"]

    # 4. PTT: CJK title not penalized as stub, Re:[情報]/[＄＄] skipped, trailing `--` & `:D` preserved, over18 blocked
    ptt_src = SOURCE_BY_ID["ptt_wow_zh"]
    cjk_short = GlobalCommunityPost(
        source_id="ptt_wow_zh:M.9", community="PTT WOW", culture_code="zh", source_lang="zh",
        title="[閒聊] 副本假坦貓德秒按需求笑死", body="", likes=40, comments_count=20,
    )
    ev_cjk = evaluate_universal_story(cjk_short)
    assert "title_only_stub" not in ev_cjk.disqualifiers
    assert ev_cjk.verdict in ("STRONG", "GOD_STORY")

    ptt_html = """
    <div class="r-ent"><div class="nrec">9</div><div class="title"><a href="/bbs/WOW/M.1.A.html">Re: [情報] 永恆 Hotfix</a></div></div>
    <div class="r-ent"><div class="nrec">4</div><div class="title"><a href="/bbs/WOW/M.2.A.html">[＄＄] 交易區</a></div></div>
    <div class="r-ent"><div class="nrec">35</div><div class="title"><a href="/bbs/WOW/M.3.A.html">[閒聊] 副本全需獵人搶補師法杖</a></div></div>
    """
    assert [p.source_id for p in parse_ptt_board_list(ptt_html, ptt_src)] == ["ptt_wow_zh:M.3.A"]

    ptt_detail = """
    <div id="main-content">
      <div class="article-metaline"><span>作者</span></div>
      打副本遇到假坦貓德補到沒魔
      --
      <span class="f2">※ 發信站: 批踢踢實業坊</span>
      <div class="push"><span class="push-content">: :D 笑死</span></div>
    </div>
    """
    detailed = parse_ptt_post_detail(ptt_detail, cjk_short)
    assert detailed.body == "打副本遇到假坦貓德補到沒魔"
    assert detailed.comments == [":D 笑死"]

    with pytest.raises(CommunityAccessBlockedError):
        _check_response_not_blocked('<div class="over18-notice">我已年滿十八歲</div>', 200)

    # 5. Browser-exported Reddit single-thread JSON `[post_listing, comments_listing]`
    thread_json = [
        {
            "data": {
                "children": [
                    {
                        "data": {
                            "id": "th99",
                            "subreddit": "classicwow",
                            "title": "Tank asked everyone to turn around before wall skip",
                            "selftext": 'Before the dungeon wall skip our tank typed "turn around I cannot jump if watched" haha.',
                            "ups": 900,
                            "num_comments": 120,
                        }
                    }
                ]
            }
        },
        {
            "data": {
                "children": [
                    {"data": {"body": "[deleted]"}},
                    {"data": {"body": "Same thing happened to me in Wailing Caverns!"}},
                ]
            }
        },
    ]
    thread_file = tmp_path / "reddit_thread.json"
    thread_file.write_text(json.dumps(thread_json), encoding="utf-8")
    loaded_thread = load_posts_from_json(thread_file)
    assert len(loaded_thread) == 1
    assert loaded_thread[0].comments == ["Same thing happened to me in Wailing Caverns!"]
    assert evaluate_universal_story(loaded_thread[0]).verdict == "GOD_STORY"


def test_overseas_fresh_scout_cross_format_dedup_ptt_pagination_disqualifiers_and_topic_saturation() -> None:
    """Verify cross-format dedup, KR default-off, PTT multi-page + low-push enrich, tightened disqualifiers, and saturation guard."""
    from wow_sloptoon.global_scout import (
        expand_global_source_id_aliases,
        source_id_is_already_produced,
    )

    # 1. Cross-format source ID aliases match historical `eu_de_340748`, `fr135960`, `de340356`, and `blizz_*:<id>`
    assert "blizz_eu_de:340748" in expand_global_source_id_aliases("eu_de_340748")
    assert "blizz_eu_fr:135960" in expand_global_source_id_aliases("fr135960")
    assert source_id_is_already_produced("blizz_eu_de:340748", {"eu_de_340748"})
    assert source_id_is_already_produced("blizz_eu_fr:135960", {"fr135960"})
    assert source_id_is_already_produced("blizz_eu_es:81247", {"eu_es_81247"})
    assert not source_id_is_already_produced("blizz_eu_de:999999", {"eu_de_340748"})

    # 2. KR Battle.net forum is disabled in default overseas scans; overseas forums + PTT remain enabled
    assert SOURCE_BY_ID["blizz_kr_ko"].default_enabled is False
    assert SOURCE_BY_ID["ptt_wow_zh"].default_enabled is True
    assert SOURCE_BY_ID["blizz_eu_de"].default_enabled is True
    assert "period=monthly" in SOURCE_BY_ID["blizz_eu_de"].list_url

    # 3. Tightened disqualifiers filter real-world meta/nerf/token/streamer/latency noise
    for noise in (
        GlobalCommunityPost(
            source_id="blizz_eu_de:340900", community="Blizzard EU-DE Forums", culture_code="de", source_lang="de",
            title="Massiver Raidnerf nach 24h in Forever", body="Der Raid Boss wurde generft, Tank und Heiler weinen.", likes=90, comments_count=50,
        ),
        GlobalCommunityPost(
            source_id="blizz_us_en:2449000", community="Blizzard US-EN Forums", culture_code="en", source_lang="en",
            title="High latency in dungeons (2,264 ms)", body="My tank keeps wiping because world ping hits 2,264 ms.", likes=40, comments_count=20,
        ),
        GlobalCommunityPost(
            source_id="blizz_eu_es:80936", community="Blizzard EU-ES Forums", culture_code="es", source_lang="es",
            title="Ficha (en Europa) a 600k. Y ahora que?", body="El precio de la ficha no para de subir.", likes=57, comments_count=81,
        ),
        GlobalCommunityPost(
            source_id="blizz_us_en:2419845", community="Blizzard US-EN Forums", culture_code="en", source_lang="en",
            title="The Ziqo Punishment", body="Streamer punishment debate on mage pvp.", likes=500, comments_count=120,
        ),
        GlobalCommunityPost(
            source_id="blizz_eu_en:650608", community="Blizzard EU-EN Forums", culture_code="en", source_lang="en",
            title="Add Dungeon/BG Finders", body="Please add dungeon finder for tanks and healers.", likes=34, comments_count=13,
        ),
        GlobalCommunityPost(
            source_id="blizz_eu_es:80967", community="Blizzard EU-ES Forums", culture_code="es", source_lang="es",
            title="¿Qué es un exploit?", body="Debate sobre exploits en Forever.", likes=49, comments_count=40,
        ),
        GlobalCommunityPost(
            source_id="blizz_eu_fr:135885", community="Blizzard EU-FR Forums", culture_code="fr", source_lang="fr",
            title="La barrière de la langue gâche mon expérience sur WoW Forever",
            body="En donjon personne ne parle français, la barrière de la langue est pénible.",
            likes=48, comments_count=37,
        ),
        GlobalCommunityPost(
            source_id="blizz_eu_en:651000", community="Blizzard EU-EN Forums", culture_code="en", source_lang="en",
            title="Language barrier in EU dungeon groups",
            body="Our tank and healer couldn't understand each other because of the language barrier.",
            likes=65, comments_count=30,
        ),
    ):
        assert evaluate_universal_story(noise).verdict == "SKIP", f"Expected SKIP for {noise.source_id}: {noise.title}"

    # 4. Multi-page PTT pagination (`上頁`) + low-push (`likes=4`) body enrichment via MockTransport
    ptt_page1 = """
    <div class="btn-group-paging"><a class="btn wide" href="/bbs/WOW/index100.html">‹ 上頁</a></div>
    <div class="r-ent"><div class="nrec">5</div><div class="title"><a href="/bbs/WOW/M.101.A.html">[閒聊] 永恆很好玩</a></div></div>
    """
    ptt_page2 = """
    <div class="r-ent"><div class="nrec">6</div><div class="title"><a href="/bbs/WOW/M.102.A.html">[閒聊] 術士燒血為什麼都不補？</a></div></div>
    """
    ptt_detail_102 = """
    <div id="main-content">
      <div class="article-metaline"><span>作者</span></div>
      打副本遇到術士一直生命分流燒血燒到剩10%，結果奶媽完全不補他，大家在旁邊看笑死！
      --
      <span class="f2">※ 發信站: 批踢踢實業坊</span>
      <div class="push"><span class="push-content">: 術士燒血本來就自己吸回來啊笑死</span></div>
    </div>
    """

    def _ptt_handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        if u.endswith("/bbs/WOW/index.html"):
            return httpx.Response(200, text=ptt_page1)
        if u.endswith("/bbs/WOW/index100.html"):
            return httpx.Response(200, text=ptt_page2)
        if u.endswith("/bbs/WOW/M.102.A.html"):
            return httpx.Response(200, text=ptt_detail_102)
        return httpx.Response(404, text="not found")

    with httpx.Client(transport=httpx.MockTransport(_ptt_handler)) as client:
        scout = GlobalCommunityScout(client=client)
        rep = scout.scout_sources(source_ids=["ptt_wow_zh"], enrich_top_per_source=5)
    assert any(c.post.source_id == "ptt_wow_zh:M.102.A" and "生命分流" in c.post.body for c in rep.candidates)

    # 5. Archive topic saturation guard penalizes repeated dungeon clichés and filters them under `fresh_only=True`
    archive_digests = [
        ("#28:forever_tank_service_50g", "forever tank service 50g Tank Charging 50g Per Dungeon"),
    ]
    already_done = GlobalCommunityPost(
        source_id="blizz_eu_de:340748", community="Blizzard EU-DE Forums", culture_code="de", source_lang="de",
        title="Gold fürs Tanken in Instanzen!", body="Unser Tank will 50g für die Inze, lol!", likes=80, comments_count=30,
    )
    saturated_repeat = GlobalCommunityPost(
        source_id="blizz_eu_fr:999001", community="Blizzard EU-FR Forums", culture_code="fr", source_lang="fr",
        title="Un tank demande 50g en donjon pour tank service",
        body="Notre tank réclame 50g en tank service avant le premier boss, finalement tout le groupe rigole !",
        likes=60, comments_count=25,
    )
    fresh_warlock = GlobalCommunityPost(
        source_id="ptt_wow_zh:M.102.A", community="PTT WOW", culture_code="zh", source_lang="zh",
        title="[閒聊] 術士燒血為什麼都不補？",
        body="打副本遇到術士一直生命分流燒血燒到剩10%，結果補師淡定喝水完全不補他，大家笑死！",
        likes=89, comments_count=30,
    )
    ranked_all = rank_global_stories(
        [already_done, saturated_repeat, fresh_warlock],
        existing_source_ids={"eu_de_340748"},
        existing_archive_digests=archive_digests,
        fresh_only=False,
    )
    assert [c.post.source_id for c in ranked_all] == ["ptt_wow_zh:M.102.A", "blizz_eu_fr:999001"]
    assert ranked_all[0].evaluation.saturated_topics == []
    assert "tank_mercenary_tax" in ranked_all[1].evaluation.saturated_topics
    assert ranked_all[1].evaluation.verdict == "MAYBE"

    ranked_fresh = rank_global_stories(
        [already_done, saturated_repeat, fresh_warlock],
        existing_source_ids={"eu_de_340748"},
        existing_archive_digests=archive_digests,
        fresh_only=True,
    )
    assert [c.post.source_id for c in ranked_fresh] == ["ptt_wow_zh:M.102.A"]
