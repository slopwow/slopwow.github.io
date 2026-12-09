"""Unified 6-Language Global Webcomic Engine (`EN`, `DE`, `FR`, `ES`, `ZH`, `KO`).

Supports simultaneous single-draw multi-language publishing ("1 draw -> 6 languages"):
- `en` (`site/en/`, `data/en/`) — English (`@slopwowtoon`)
- `de` (`site/de/`, `data/de/`) — Deutsch (`@slopwowtoon`)
- `fr` (`site/fr/`, `data/fr/`) — Français (`@slopwowtoon`)
- `es` (`site/es/`, `data/es/`) — Español (`@slopwowtoon`)
- `zh` (`site/zh/`, `data/zh/`) — 繁體中文 (`@slopwowtoon`)
- `ko` (`site/ko/`, `data/ko/`) — 한국어 (`@slopwowtoon`)

Follows tasteskill 2.5.1 Sheet & Ink editorial design discipline:
- Pure `#FFFFFF` manga paper, `#F5F5F3` subtle step, `#141414` crisp ink, `#1A4BE0` link accent
- Monochrome Swiss-editorial language switcher (`EN · DE · FR · ES · ZH · KR`) with smart episode-sync
  routing (`story_key`), `44px` tap targets, full keyboard accessibility, and zero flag-emoji clutter
- Full `<link rel="alternate" hreflang="...">` SEO matrix across all 6 language editions
- Per-country X (Twitter) branding banners (`1500x500`), OG cards (`1200x630`), and 4-card swipe kits
"""

from __future__ import annotations

import hashlib
import html
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import quote

from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict, Field

from wow_sloptoon.ads_support import (
    POLICY_COPY,
    load_ads_config,
    render_ad_slot_html,
    render_ads_head_tags,
    render_episode_notes_html,
    render_policy_page_html,
)
from wow_sloptoon.cast import CAST_BIBLE, CastMember, resolve_cast_member
from wow_sloptoon.composer import (
    LOCALE_COMPOSER_PRESETS,
    PURE_WHITE,
    ComposeResult,
    compose_episode,
    draw_4x_rect_border,
)
from wow_sloptoon.config import DEFAULT_ARCHIVE_BASE_URL
from wow_sloptoon.global_culture import audit_global_script
from wow_sloptoon.models import EpisodeScript
from wow_sloptoon.reaction_pack import STICKERS_UI, render_stickers_page_html


@dataclass(frozen=True)
class LocaleCastText:
    name: str
    race: str
    wow_class: str
    faction_label: str
    role_tag: str
    personality: str
    tags: tuple[str, ...]
    companion_name: str = ""
    companion_desc: str = ""


@dataclass(frozen=True)
class GlobalLocaleConfig:
    code: str                 # Internal key: "en", "de", "fr", "es", "zh", "ko"
    iso_short: str            # Switcher badge: "EN", "DE", "FR", "ES", "ZH", "KR"
    html_lang: str            # HTML lang attr: "en", "de", "fr", "es", "zh-Hant", "ko"
    og_locale: str            # og:locale: "en_US", "de_DE", "fr_FR", "es_ES", "zh_TW", "ko_KR"
    hreflang: str             # hreflang attr: "en", "de", "fr", "es", "zh-Hant", "ko"
    native_label: str         # Switcher label: "English", "Deutsch", "Français", "Español", "繁體中文", "한국어"
    region_hint: str          # Short muted subtitle in switcher dropdown
    route_dir: str            # Site subdir: "en", "de", "fr", "es", "zh", "ko"
    data_dir_name: str        # Data subdir: "en", "de", "fr", "es", "zh", "ko"
    ep_prefix: str            # Episode ID prefix: "en", "de", "fr", "es", "zh", "ko"
    site_name: str
    site_tagline: str
    site_description: str
    legal_notice: str
    x_handle: str
    x_profile_url: str
    x_hashtags: str
    x_location: str
    x_bio: str
    header_kicker: str
    header_line1: str
    header_line2: str
    ui: Mapping[str, str]
    cast: Mapping[str, LocaleCastText]


class GlobalEpisodeRecord(BaseModel):
    """Archive index metadata for one localized episode (`data/<locale>/episodes.json`)."""

    model_config = ConfigDict(extra="ignore")

    episode_id: str = Field(..., description="Zero-padded episode ID such as 'de001' or 'rd001'.")
    episode_number: int = Field(..., ge=1, description="Sequential episode number.")
    story_key: str = Field(
        default="",
        description="Shared cross-language story identifier (e.g. 'reddit_wall_skip') for instant language switching.",
    )
    subreddit: str = Field(
        default="",
        description="Optional internal source tag (not displayed in public reader cards).",
    )
    title: str = Field(..., description="Localized comic strip title.")
    subtitle: str = Field(..., description="Short localized comic strip summary.")
    created_at: str = Field(..., description="ISO-8601 publication timestamp.")
    cut_count: int = Field(..., ge=1, description="Number of comic cuts.")
    cast_used: list[str] = Field(default_factory=list)
    full_image_rel: str = Field(...)
    thumb_image_rel: str = Field(...)
    page_images_rel: list[str] = Field(default_factory=list)
    x_hook: str = Field(default="")


# ---------------------------------------------------------------------------
# Localized 9-Character Cast Dictionaries (DE / FR / ES / KO-Reddit)
# ---------------------------------------------------------------------------

_DE_CAST: dict[str, LocaleCastText] = {
    "orc_warrior": LocaleCastText(
        "Ork-Kriegerin", "Ork", "Krieger", "Horde", "Sturmangriff-Tank",
        "Stürmt zuerst los und fragt erst später nach Heilung.",
        ("Tank", "Sturmangriff", "Wut"),
    ),
    "undead_paladin": LocaleCastText(
        "Untote Paladina", "Untote", "Paladin", "Horde", "Trockener Schutz-Tank",
        "Dauermüde unter ihrer Schädelkappe, hält aber jede Aggro mit eiskalten Sprüchen.",
        ("Schutz", "Trocken", "Gottesschild"),
    ),
    "gnome_rogue": LocaleCastText(
        "Gnom-Schurkin", "Gnom", "Schurke", "Allianz", "Chaos-Schurkin",
        "Plündert Quest-Truhen mitten im Kampf und drückt sofort Verschwinden.",
        ("Verstohlenheit", "Verschwinden", "Beute"),
    ),
    "dwarf_hunter": LocaleCastText(
        "Zwergen-Jägerin", "Zwerg", "Jäger", "Allianz", "Entspannte Fernkämpferin",
        "Schaut Wipes aus sicherer Entfernung zu und lässt ihr Bärenjunges pullen.",
        ("Fernkampf", "Totstellen", "Pet-Pull"),
        "Babybär", "Runder kleiner Braunbär mit grünem Schal.",
    ),
    "troll_shaman": LocaleCastText(
        "Troll-Schamanin", "Troll", "Schamane", "Horde", "Laute Kommentatorin",
        "Kommentiert jeden Dungeon-Fehler live und lacht am lautesten beim Wipe.",
        ("Totems", "Schaden", "Laut"),
    ),
    "tauren_druid": LocaleCastText(
        "Tauren-Druidin", "Tauren", "Druide", "Horde", "Gutmütige Heilerin",
        "Bestellt sechs Stapel Magierwasser und würfelt selbst bei grüner Beute Gier.",
        ("Wiederherstellung", "OOM", "Würfel"),
    ),
    "nightelf_priest": LocaleCastText(
        "Nachtelf-Priesterin", "Nachtelf", "Priester", "Allianz", "Höfliche Droh-Heilerin",
        "Geduldig solange das Mana reicht — danach lächelt sie und spart sich die Heilung.",
        ("Heilung", "Mana", "Gedankenkontrolle"),
    ),
    "human_warlock": LocaleCastText(
        "Menschen-Hexenmeisterin", "Mensch", "Hexenmeister", "Allianz", "Fleißige Beschwörerin",
        "Verbraucht alle Seelensplitter für faule Mitspieler — stets mit ihrem Leerwandler.",
        ("Beschwörung", "Seelensplitter", "Dämonologie"),
        "Leerwandler", "Kugeliger lila Schattenbegleiter mit Sternenbauch.",
    ),
    "skyborne_mage": LocaleCastText(
        "Himmels-Magierin", "Himmelsgeborene", "Magier", "Neutral", "Wasser-Automat",
        "Will nur einmal in Ruhe zum Auktionshaus ohne nach Brot und Wasser gefragt zu werden.",
        ("Arkan", "Portale", "Schaf"),
    ),
}

_FR_CAST: dict[str, LocaleCastText] = {
    "orc_warrior": LocaleCastText(
        "Guerrière orque", "Orque", "Guerrier", "Horde", "Tank fonceuse",
        "Charge d'abord, demande des soins ensuite.",
        ("Tank", "Charge", "Rage"),
    ),
    "undead_paladin": LocaleCastText(
        "Paladine mort-vivante", "Mort-vivante", "Paladin", "Horde", "Tank blasée",
        "Éternellement fatiguée sous son bonnet crâne, elle garde l'aggro avec un calme glacé.",
        ("Protection", "Pince-sans-rire", "Bulle"),
    ),
    "gnome_rogue": LocaleCastText(
        "Voleuse gnome", "Gnome", "Voleur", "Alliance", "Fouteuse de bazar",
        "Pique les coffres de quête en plein combat et lance Disparition dès que ça chauffe.",
        ("Camouflage", "Disparition", "Pickpocket"),
    ),
    "dwarf_hunter": LocaleCastText(
        "Chasseresse naine", "Naine", "Chasseur", "Alliance", "Tireuse zen",
        "Regarde le wipe de loin, clique Besoin sans réfléchir et laisse son ourson tanker.",
        ("Distance", "Feindre la mort", "Pull pet"),
        "Bébé ours", "Ourson brun tout rond avec une écharpe verte.",
    ),
    "troll_shaman": LocaleCastText(
        "Chamane trolle", "Trolle", "Chaman", "Horde", "Commentatrice survoltée",
        "Commente chaque erreur en direct et explose de rire au moindre drame de donjon.",
        ("Totems", "DPS", "Bavarde"),
    ),
    "tauren_druid": LocaleCastText(
        "Druidesse taurène", "Taurène", "Druide", "Horde", "Soigneuse au grand cœur",
        "Demande six piles d'eau au mage et passe Cupi sur le butin vert.",
        ("Restauration", "OOM", "Dés"),
    ),
    "nightelf_priest": LocaleCastText(
        "Prêtresse elfe de la nuit", "Elfe de la nuit", "Prêtre", "Alliance", "Soigneuse redoutable",
        "Patiente tant qu'il reste du mana ; dépassez la limite et les soins s'arrêtent.",
        ("Soin", "Mana", "Contrôle mental"),
    ),
    "human_warlock": LocaleCastText(
        "Démoniste humaine", "Humaine", "Démoniste", "Alliance", "Taxi d'invocation",
        "Brûle tous ses éclats d'âme pour invoquer le groupe, escortée par son Marcheur du Vide.",
        ("Invocations", "Éclats d'âme", "Démonologie"),
        "Marcheur du Vide", "Petit compagnon violet étoilé aux bracelets dorés.",
    ),
    "skyborne_mage": LocaleCastText(
        "Mage céleste", "Céleste", "Mage", "Neutre", "Distributeur d'eau",
        "Rêve d'aller à l'hôtel des ventes sans qu'on lui réclame de l'eau conjurée.",
        ("Arcanes", "Portails", "Mouton"),
    ),
}

_ES_CAST: dict[str, LocaleCastText] = {
    "orc_warrior": LocaleCastText(
        "Guerrera orca", "Orca", "Guerrero", "Horda", "Tanque impulsiva",
        "Carga primero y pide curas después.",
        ("Tanque", "Cargar", "Ira"),
    ),
    "undead_paladin": LocaleCastText(
        "Paladina no-muerta", "No-muerta", "Paladín", "Horda", "Tanque imperturbable",
        "Siempre agotada bajo su gorro de calavera, pero sujeta el agro con humor seco.",
        ("Protección", "Impasible", "Pompa"),
    ),
    "gnome_rogue": LocaleCastText(
        "Pícara gnoma", "Gnoma", "Pícaro", "Alianza", "Traviesa caótica",
        "Roba cofres de misión en pleno combate y usa Esfumarse al segundo siguiente.",
        ("Sigilo", "Esfumarse", "Robo"),
    ),
    "dwarf_hunter": LocaleCastText(
        "Cazadora enana", "Enana", "Cazador", "Alianza", "Tiradora relajada",
        "Mira el wipe a distancia máxima y deja que su osito pullée toda la sala.",
        ("Distancia", "Fingir muerte", "Pull de mascota"),
        "Osito", "Osezno marrón redondito con bufanda verde.",
    ),
    "troll_shaman": LocaleCastText(
        "Chamana trol", "Trol", "Chamán", "Horda", "Narradora explosiva",
        "Narra cada fallo del grupo y se parte de risa en cuanto explota el drama.",
        ("Tótems", "Daño", "Ruidosa"),
    ),
    "tauren_druid": LocaleCastText(
        "Druida tauren", "Tauren", "Druida", "Horda", "Sanadora bonachona",
        "Pide seis montones de agua al mago y tira Codicia por el botín verde.",
        ("Restauración", "Sin maná", "Dados"),
    ),
    "nightelf_priest": LocaleCastText(
        "Sacerdotisa elfa de la noche", "Elfa de la noche", "Sacerdote", "Alianza", "Sanadora temible",
        "Paciente mientras haya maná; si cruzas la línea, sonríe y deja de curarte.",
        ("Curación", "Maná", "Control mental"),
    ),
    "human_warlock": LocaleCastText(
        "Bruja humana", "Humana", "Brujo", "Alianza", "Invocadora abnegada",
        "Gasta todos sus fragmentos de alma invocando al grupo junto a su Abisario.",
        ("Invocaciones", "Fragmentos", "Demonología"),
        "Abisario", "Compañero morado estrellado con brazaletes dorados.",
    ),
    "skyborne_mage": LocaleCastText(
        "Maga celeste", "Celeste", "Mago", "Neutral", "Máquina de agua",
        "Solo quiere llegar a la casa de subastas sin que le pidan pan ni agua.",
        ("Arcano", "Portales", "Oveja"),
    ),
}

_KO_REDDIT_CAST: dict[str, LocaleCastText] = {
    "orc_warrior": LocaleCastText(
        "오크 전사", "오크", "전사", "호드", "선돌진 탱커",
        "일단 돌진부터 박고 힐러 마나는 나중에 확인하는 열혈 탱커.",
        ("탱커", "돌진", "분노"),
    ),
    "undead_paladin": LocaleCastText(
        "언데드 성기사", "언데드", "성기사", "호드", "무표정 팩폭 탱커",
        "해골 모자 아래 늘 피곤한 눈빛이지만 단호한 한마디로 파티 드라마를 종결합니다.",
        ("보호", "팩폭", "천보"),
    ),
    "gnome_rogue": LocaleCastText(
        "노움 도적", "노움", "도적", "얼라이언스", "장난꾸러기 암살자",
        "퀘스트 상자를 쓱 챙기고 어그로가 튀는 순간 소멸로 증발하는 트러블메이커.",
        ("은신", "소멸", "상자 스틸"),
    ),
    "dwarf_hunter": LocaleCastText(
        "드워프 사냥꾼", "드워프", "사냥꾼", "얼라이언스", "마이웨이 원딜",
        "최대 사거리에서 전멸을 구경하고 아기 곰에게 방 전체 풀링을 맡깁니다.",
        ("원거리", "죽척", "펫 풀링"),
        "아기 곰", "초록 스카프를 두른 동글동글한 갈색 아기 곰.",
    ),
    "troll_shaman": LocaleCastText(
        "트롤 주술사", "트롤", "주술사", "호드", "시끌벅적 중계꾼",
        "던전 사고가 터질 때마다 실시간으로 중계하며 가장 크게 웃는 분위기 메이커.",
        ("토템", "딜미터기", "입담"),
    ),
    "tauren_druid": LocaleCastText(
        "타우렌 드루이드", "타우렌", "드루이드", "호드", "순둥이 힐러",
        "법사에게 물 6덩이를 부탁하고 녹템에도 착하게 차비를 누르는 힐러.",
        ("회복", "마나오링", "주사위"),
    ),
    "nightelf_priest": LocaleCastText(
        "나이트엘프 사제", "나이트엘프", "사제", "얼라이언스", "상냥한 협박 힐러",
        "마나가 남을 땐 천사지만 선을 넘으면 웃으면서 힐을 끊고 정신 지배를 겁니다.",
        ("힐러", "마나", "정신 지배"),
    ),
    "human_warlock": LocaleCastText(
        "인간 흑마법사", "인간", "흑마법사", "얼라이언스", "성실한 소환 택시",
        "영혼석을 몽땅 태워 파티원을 소환하며 늘 별빛 공허방랑자와 함께 다닙니다.",
        ("소환", "영혼석", "악마학"),
        "공허방랑자", "황금 팔찌와 별빛 배를 가진 동글동글 보라 공허방랑자.",
    ),
    "skyborne_mage": LocaleCastText(
        "스카이본 마법사", "스카이본", "마법사", "중립", "물빵 자판기",
        "버프나 물빵 요청 없이 평화롭게 경매장 한 번 가 보는 게 소원인 법사.",
        ("비전", "포탈", "양변"),
    ),
}


_ZH_CAST: dict[str, LocaleCastText] = {
    "orc_warrior": LocaleCastText(
        "獸人戰士", "獸人", "戰士", "部落", "先衝鋒坦克",
        "永遠先衝鋒開怪，補師有沒有魔等倒坦再說。",
        ("坦克", "衝鋒", "怒氣"),
    ),
    "undead_paladin": LocaleCastText(
        "不死族聖騎士", "不死族", "聖騎士", "部落", "厭世冷面坦",
        "骷髏頭套下永遠睡眼惺忪，卻能用最淡定的吐嘈終結副本鬧劇。",
        ("防護", "冷面笑匠", "無敵"),
    ),
    "gnome_rogue": LocaleCastText(
        "地精盜賊", "地精", "盜賊", "聯盟", "搗蛋潛行賊",
        "打怪打到一半順手摸走任務寶箱，一拉到仇恨就秒按消失跑路。",
        ("潛行", "消失", "摸箱"),
    ),
    "dwarf_hunter": LocaleCastText(
        "矮人獵人", "矮人", "獵人", "聯盟", "佛系遠程",
        "站在最遠距離看全團滅團，然後放著小熊把整間房間引爆。",
        ("遠程", "假死", "寶寶引怪"),
        "小棕熊", "圍著綠色圍巾的圓滾滾小棕熊。",
    ),
    "troll_shaman": LocaleCastText(
        "食人妖薩滿", "食人妖", "薩滿", "部落", "大嗓門實況主",
        "每個副本失誤都要大聲播報，看到隊友翻車笑得比誰都開心。",
        ("圖騰", "傷害表", "大嗓門"),
    ),
    "tauren_druid": LocaleCastText(
        "牛頭人德魯伊", "牛頭人", "德魯伊", "部落", "溫柔老實補",
        "會一次向法師要六組麵包水，連綠裝都乖乖按貪婪的良心補師。",
        ("恢復", "沒魔", "骰子"),
    ),
    "nightelf_priest": LocaleCastText(
        "夜精靈牧師", "夜精靈", "牧師", "聯盟", "笑裡藏刀補",
        "有魔時像天使一樣溫柔，踩到地雷就笑著放生兼心靈控制。",
        ("補師", "法力", "心靈控制"),
    ),
    "human_warlock": LocaleCastText(
        "人類術士", "人類", "術士", "聯盟", "免費拉人計程車",
        "燒光靈魂碎片把全隊拉到副本門口，身邊永遠跟著星空藍胖。",
        ("召喚", "靈魂碎片", "惡魔學識"),
        "虛無行者", "戴著金色護腕的圓滾滾星空紫色小藍胖。",
    ),
    "skyborne_mage": LocaleCastText(
        "天裔法師", "天裔", "法師", "中立", "行動麵包機",
        "唯一的心願是安安靜靜去趟拍賣場，不要再被攔下來要水喝。",
        ("秘法", "傳送門", "變形術"),
    ),
}


GLOBAL_LOCALE_ORDER: tuple[str, ...] = ("en", "de", "fr", "es", "zh", "ko")

GLOBAL_LOCALES: dict[str, GlobalLocaleConfig] = {
    "en": GlobalLocaleConfig(
        code="en",
        iso_short="EN",
        html_lang="en",
        og_locale="en_US",
        hreflang="en",
        native_label="English",
        region_hint="Global",
        route_dir="en",
        data_dir_name="en",
        ep_prefix="en",
        site_name="SlopWowToon",
        site_tagline="Original six-panel fantasy MMO comic strips",
        site_description=(
            "Original six-panel fantasy MMO comic strips starring nine chibi adventurers "
            "and two tiny companions. Pure white panels, free to read in your browser."
        ),
        legal_notice=(
            "SlopWowToon is an unofficial fan-made comedy webcomic inspired by classic Azeroth adventures. "
            "All scripts and situations are original parody fan fiction, not affiliated with Blizzard Entertainment."
        ),
        x_handle="@slopwowtoon",
        x_profile_url="https://x.com/slopwowtoon",
        x_hashtags="#WorldOfWarcraft #WoWClassic #Webcomic #MMORPG",
        x_location="Azeroth",
        x_bio="Original six-panel fantasy MMO comedy strips. Nine chibi adventurers, pure white panels. Archive: slopwow.github.io/en",
        header_kicker="ORIGINAL COMIC STRIPS",
        header_line1="Six-panel fantasy MMO comedy strips.",
        header_line2="Nine chibi adventurers. Pure white panels.",
        ui={},
        cast={},
    ),
    "de": GlobalLocaleConfig(
        code="de",
        iso_short="DE",
        html_lang="de",
        og_locale="de_DE",
        hreflang="de",
        native_label="Deutsch",
        region_hint="DACH / EU",
        route_dir="de",
        data_dir_name="de",
        ep_prefix="de",
        site_name="SlopWowToon",
        site_tagline="Originale Sechs-Panel-MMO-Comics auf Deutsch",
        site_description=(
            "Sechs-Panel-Fantasy-MMO-Comics auf Deutsch mit neun Chibi-Abenteurerinnen "
            "und zwei winzigen Begleitern. Kostenlos direkt im Browser lesen."
        ),
        legal_notice=(
            "SlopWowToon ist ein inoffizieller Fan-Webcomic inspiriert von klassischen Azeroth-Abenteuern. "
            "Alle Geschichten sind originale Parodien und stehen in keiner Verbindung zu Blizzard Entertainment."
        ),
        x_handle="@slopwowtoon",
        x_profile_url="https://x.com/slopwowtoon",
        x_hashtags="#WorldOfWarcraft #WoWClassic #Webcomic #MMORPG #Deutsch",
        x_location="Azeroth (EU-DE)",
        x_bio="Originale 6-Panel-MMO-Comedy-Strips auf Deutsch. Neun Chibi-Helden, reinweiße Panels. Archiv: slopwow.github.io/de",
        header_kicker="DEUTSCHE COMIC-EDITION",
        header_line1="Sechs-Panel-MMO-Comedy auf Deutsch.",
        header_line2="Neun Chibi-Helden. Reinweiße Panels.",
        ui={
            "skip": "Zum Inhalt springen",
            "nav_strips": "Strips",
            "nav_cast": "Charaktere",
            "nav_random": "Zufall",
            "nav_follow": "Auf X folgen",
            "lang_aria": "Sprache wählen",
            "hero_meta_count": "{n} Strips online · {handle}",
            "hero_meta_soon": "Deutsche Edition · {handle}",
            "hero_h1": "Sechs-Panel-MMO-Comics auf Deutsch.",
            "hero_lead": (
                "Kurze Dungeon- und PvP-Comedy aus WoW Forever mit neun Chibi-Abenteurerinnen."
            ),
            "cta_latest": "Neuesten Strip lesen",
            "cta_cast": "Charaktere ansehen",
            "cta_en_fallback": "Englisches Archiv öffnen",
            "cta_follow": "{handle} folgen",
            "archive_h2": "Alle deutschen Strips",
            "archive_count": "{v} von {t} Strips",
            "search_ph": "Titel oder Klasse suchen",
            "sort_newest": "Neueste zuerst",
            "sort_oldest": "Älteste zuerst",
            "tab_all": "Alle",
            "empty_msg": "Keine Strips für diese Suche oder Figur gefunden.",
            "empty_reset": "Filter zurücksetzen",
            "coming_title": "Neue WoW-Forever-Originale auf Deutsch starten in Kürze.",
            "coming_body": (
                "Jede neue Folge wird zeitgleich auf Englisch, Deutsch, Französisch, "
                "Spanisch, Chinesisch (繁體) und Koreanisch veröffentlicht."
            ),
            "read_mark": "Gelesen",
            "panels_unit": "Panels",
            "all_strips": "Alle Strips",
            "mode_full": "Komplett",
            "mode_pages": "Seitenweise",
            "copy_link": "Link kopieren",
            "copied": "Kopiert",
            "copied_toast": "Link in die Zwischenablage kopiert",
            "share_x": "Auf X teilen",
            "random_strip": "Zufälliger Strip",
            "action_follow": "Folge {handle} auf X für neue deutsche Strips.",
            "prev_strip": "Vorheriger Strip",
            "next_strip": "Nächster Strip",
            "ep01_label": "Folge 01",
            "latest_reached": "Neueste Folge erreicht",
            "more_strips": "Weitere Strips",
            "cast_meta": "9 Abenteurerinnen · 2 Begleiter",
            "cast_h1": "Die neun Chibi-Charaktere.",
            "cast_lead": (
                "Neun feste Figuren aus Horde, Allianz und den Himmelsgeborenen sowie Babybär und Leerwandler. "
                "Klicke auf einen Charakterbogen für die volle 3-Seiten-Ansicht."
            ),
            "cast_h2": "Charakterprofile",
            "cast_count": "{n} Charaktere",
            "cast_filtered": "{v} von {t} Charakteren",
            "faction_all": "Alle",
            "faction_horde": "Horde",
            "faction_alliance": "Allianz",
            "faction_skyborne": "Neutral",
            "ep_count_unit": "{n} Folgen",
            "view_strips": "Strips ansehen",
            "footer_desc": (
                "Originale Sechs-Panel-MMO-Comedy-Strips mit neun Chibi-Figuren. "
                "Aktuell {n} deutsche Folgen kostenlos im Browser."
            ),
            "footer_all": "Alle Strips",
            "footer_cast": "Charaktere",
            "footer_langs": "Sprachen",
            "cta_card_sub": "Originale Sechs-Panel-MMO-Comedy auf Deutsch.",
            "cta_card_follow": "Folge {handle} auf X",
            "cta_card_foot": "Alle Strips kostenlos im Browser lesen.",
        },
        cast=_DE_CAST,
    ),
    "fr": GlobalLocaleConfig(
        code="fr",
        iso_short="FR",
        html_lang="fr",
        og_locale="fr_FR",
        hreflang="fr",
        native_label="Français",
        region_hint="FR / BE / QC",
        route_dir="fr",
        data_dir_name="fr",
        ep_prefix="fr",
        site_name="SlopWowToon",
        site_tagline="BD humoristiques MMO originales en six cases",
        site_description=(
            "BD humoristiques fantasy MMO en six cases avec neuf aventurières chibi "
            "et deux petits compagnons. Lecture gratuite dans votre navigateur."
        ),
        legal_notice=(
            "SlopWowToon est un webcomic parodique non officiel inspiré des aventures classiques d'Azeroth. "
            "Tous les scénarios sont des créations originales sans affiliation avec Blizzard Entertainment."
        ),
        x_handle="@slopwowtoon",
        x_profile_url="https://x.com/slopwowtoon",
        x_hashtags="#WorldOfWarcraft #WoWClassic #Webcomic #BD #MMORPG",
        x_location="Azeroth (EU-FR)",
        x_bio="BD humoristiques MMO originales en 6 cases. Neuf héroïnes chibi, planches blanches. Archive : slopwow.github.io/fr",
        header_kicker="ÉDITION FRANÇAISE BD",
        header_line1="BD MMO humoristiques en six cases.",
        header_line2="Neuf héroïnes chibi. Planches blanches.",
        ui={
            "skip": "Aller au contenu",
            "nav_strips": "Planches",
            "nav_cast": "Personnages",
            "nav_random": "Aléatoire",
            "nav_follow": "Suivre sur X",
            "lang_aria": "Choisir la langue",
            "hero_meta_count": "{n} planches en ligne · {handle}",
            "hero_meta_soon": "Édition française · {handle}",
            "hero_h1": "BD humoristiques MMO en six cases.",
            "hero_lead": (
                "Comédie de donjon et de PvP sur WoW Forever avec neuf aventurières chibi."
            ),
            "cta_latest": "Lire le dernier épisode",
            "cta_cast": "Voir les personnages",
            "cta_en_fallback": "Ouvrir l'archive anglaise",
            "cta_follow": "Suivre {handle}",
            "archive_h2": "Toutes les planches FR",
            "archive_count": "{v} sur {t} planches",
            "search_ph": "Rechercher un titre ou une classe",
            "sort_newest": "Plus récentes",
            "sort_oldest": "Plus anciennes",
            "tab_all": "Tous",
            "empty_msg": "Aucune planche ne correspond à cette recherche.",
            "empty_reset": "Réinitialiser les filtres",
            "coming_title": "Les nouvelles BD WoW Forever en français arrivent bientôt.",
            "coming_body": (
                "Chaque nouvel épisode original est publié simultanément en anglais, "
                "allemand, français, espagnol, chinois traditionnel et coréen."
            ),
            "read_mark": "Lu",
            "panels_unit": "cases",
            "all_strips": "Toutes les planches",
            "mode_full": "Planche entière",
            "mode_pages": "Page par page",
            "copy_link": "Copier le lien",
            "copied": "Copié",
            "copied_toast": "Lien copié dans le presse-papiers",
            "share_x": "Partager sur X",
            "random_strip": "Planche aléatoire",
            "action_follow": "Suivez {handle} sur X pour les nouvelles sorties en français.",
            "prev_strip": "Épisode précédent",
            "next_strip": "Épisode suivant",
            "ep01_label": "Épisode 01",
            "latest_reached": "Dernier épisode atteint",
            "more_strips": "Autres planches",
            "cast_meta": "9 aventurières · 2 compagnons",
            "cast_h1": "Rencontrez la troupe chibi.",
            "cast_lead": (
                "Neuf personnages répartis entre Horde, Alliance et Célestes, plus Bébé ours et Marcheur du Vide. "
                "Cliquez sur une fiche pour agrandir la planche complète."
            ),
            "cast_h2": "Fiches personnages",
            "cast_count": "{n} personnages",
            "cast_filtered": "{v} sur {t} personnages",
            "faction_all": "Tous",
            "faction_horde": "Horde",
            "faction_alliance": "Alliance",
            "faction_skyborne": "Céleste",
            "ep_count_unit": "{n} ép.",
            "view_strips": "Voir les planches",
            "footer_desc": (
                "BD humoristiques fantasy MMO originales en six cases. "
                "Actuellement {n} épisodes en français gratuits dans votre navigateur."
            ),
            "footer_all": "Toutes les planches",
            "footer_cast": "Personnages",
            "footer_langs": "Langues",
            "cta_card_sub": "BD humoristiques MMO originales en six cases.",
            "cta_card_follow": "Suivez {handle} sur X",
            "cta_card_foot": "Lisez chaque planche gratuitement en ligne.",
        },
        cast=_FR_CAST,
    ),
    "es": GlobalLocaleConfig(
        code="es",
        iso_short="ES",
        html_lang="es",
        og_locale="es_ES",
        hreflang="es",
        native_label="Español",
        region_hint="ES / LATAM",
        route_dir="es",
        data_dir_name="es",
        ep_prefix="es",
        site_name="SlopWowToon",
        site_tagline="Tiras cómicas MMO originales de seis viñetas",
        site_description=(
            "Tiras cómicas originales de fantasía MMO en seis viñetas con nueve aventureras chibi "
            "y dos pequeños compañeros. Lectura gratuita en tu navegador."
        ),
        legal_notice=(
            "SlopWowToon es un webcómic paródico no oficial inspirado en las aventuras clásicas de Azeroth. "
            "Todos los guiones son originales y no tienen afiliación con Blizzard Entertainment."
        ),
        x_handle="@slopwowtoon",
        x_profile_url="https://x.com/slopwowtoon",
        x_hashtags="#WorldOfWarcraft #WoWClassic #Webcomic #Comic #MMORPG",
        x_location="Azeroth (ES / LATAM)",
        x_bio="Tiras cómicas MMO originales de 6 viñetas en español. Nueve heroínas chibi, viñetas limpias. Archivo: slopwow.github.io/es",
        header_kicker="EDICIÓN EN ESPAÑOL",
        header_line1="Tiras cómicas MMO de seis viñetas.",
        header_line2="Nueve heroínas chibi. Viñetas limpias.",
        ui={
            "skip": "Saltar al contenido",
            "nav_strips": "Tiras",
            "nav_cast": "Personajes",
            "nav_random": "Aleatorio",
            "nav_follow": "Seguir en X",
            "lang_aria": "Seleccionar idioma",
            "hero_meta_count": "{n} tiras publicadas · {handle}",
            "hero_meta_soon": "Edición en español · {handle}",
            "hero_h1": "Tiras cómicas MMO de seis viñetas.",
            "hero_lead": (
                "Comedia de mazmorras y PvP en WoW Forever con nueve aventureras chibi."
            ),
            "cta_latest": "Leer última tira",
            "cta_cast": "Ver personajes",
            "cta_en_fallback": "Abrir archivo en inglés",
            "cta_follow": "Seguir a {handle}",
            "archive_h2": "Todas las tiras en español",
            "archive_count": "{v} de {t} tiras",
            "search_ph": "Buscar título o clase",
            "sort_newest": "Más recientes",
            "sort_oldest": "Más antiguas",
            "tab_all": "Todos",
            "empty_msg": "No hay tiras que coincidan con esa búsqueda.",
            "empty_reset": "Restablecer filtros",
            "coming_title": "Las nuevas tiras de WoW Forever en español llegan muy pronto.",
            "coming_body": (
                "Cada nuevo episodio original se publica a la vez en inglés, "
                "alemán, francés, español, chino tradicional y coreano."
            ),
            "read_mark": "Leído",
            "panels_unit": "viñetas",
            "all_strips": "Todas las tiras",
            "mode_full": "Tira completa",
            "mode_pages": "Por páginas",
            "copy_link": "Copiar enlace",
            "copied": "Copiado",
            "copied_toast": "Enlace copiado al portapapeles",
            "share_x": "Compartir en X",
            "random_strip": "Tira aleatoria",
            "action_follow": "Sigue a {handle} en X para nuevos estrenos en español.",
            "prev_strip": "Tira anterior",
            "next_strip": "Siguiente tira",
            "ep01_label": "Episodio 01",
            "latest_reached": "Último episodio alcanzado",
            "more_strips": "Más tiras",
            "cast_meta": "9 aventureras · 2 compañeros",
            "cast_h1": "Conoce al elenco chibi.",
            "cast_lead": (
                "Nueve personajes de la Horda, la Alianza y los Celestes, junto a Osito y Abisario. "
                "Selecciona cualquier ficha para ampliar el diseño completo."
            ),
            "cast_h2": "Perfiles de personajes",
            "cast_count": "{n} personajes",
            "cast_filtered": "{v} de {t} personajes",
            "faction_all": "Todos",
            "faction_horde": "Horda",
            "faction_alliance": "Alianza",
            "faction_skyborne": "Celeste",
            "ep_count_unit": "{n} eps.",
            "view_strips": "Ver tiras",
            "footer_desc": (
                "Tiras cómicas originales de fantasía MMO en seis viñetas. "
                "Actualmente {n} episodios en español gratis en el navegador."
            ),
            "footer_all": "Todas las tiras",
            "footer_cast": "Personajes",
            "footer_langs": "Idiomas",
            "cta_card_sub": "Tiras cómicas MMO originales de seis viñetas.",
            "cta_card_follow": "Sigue a {handle} en X",
            "cta_card_foot": "Lee cada tira gratis en tu navegador.",
        },
        cast=_ES_CAST,
    ),
    "zh": GlobalLocaleConfig(
        code="zh",
        iso_short="ZH",
        html_lang="zh-Hant",
        og_locale="zh_TW",
        hreflang="zh-Hant",
        native_label="繁體中文",
        region_hint="台灣 / 香港",
        route_dir="zh",
        data_dir_name="zh",
        ep_prefix="zh",
        site_name="SlopWowToon",
        site_tagline="艾澤拉斯六格原創魔獸喜劇漫畫",
        site_description=(
            "九位二頭身 Q 版冒險者與兩隻超萌寵物的經典魔獸六格喜劇漫畫。"
            "純白分鏡，瀏覽器免費閱讀，與英文・歐語・韓文版同步連載。"
        ),
        legal_notice=(
            "SlopWowToon 為靈感來自經典艾澤拉斯冒險的非官方同人惡搞漫畫，"
            "所有劇情皆為原創二創，與 Blizzard Entertainment 無關。"
        ),
        x_handle="@slopwowtoon",
        x_profile_url="https://x.com/slopwowtoon",
        x_hashtags="#魔獸世界 #WoWForever #經典版 #原創漫畫",
        x_location="艾澤拉斯 (台服 / 亞服)",
        x_bio="原創六格魔獸喜劇漫畫繁體中文版。九位 Q 版冒險者與兩隻寵物，免費閱讀：slopwow.github.io/zh",
        header_kicker="TRADITIONAL CHINESE EDITION",
        header_line1="艾澤拉斯六格原創魔獸喜劇漫畫。",
        header_line2="九位 Q 版冒險者・純白分鏡免費閱讀。",
        ui={
            "skip": "跳至正文",
            "nav_strips": "漫畫集數",
            "nav_cast": "角色圖鑑",
            "nav_random": "隨機一話",
            "nav_follow": "追蹤 X",
            "lang_aria": "選擇語言",
            "hero_meta_count": "已上線 {n} 話 · {handle}",
            "hero_meta_soon": "繁體中文版 · {handle}",
            "hero_h1": "艾澤拉斯六格原創魔獸喜劇漫畫。",
            "hero_lead": (
                "集結九位二頭身 Q 版冒險者與兩隻萌寵的副本・野外 PvP 爆笑日常。"
            ),
            "cta_latest": "閱讀最新一話",
            "cta_cast": "查看角色圖鑑",
            "cta_en_fallback": "先看英文原版",
            "cta_follow": "追蹤 {handle}",
            "archive_h2": "全部繁體中文漫畫",
            "archive_count": "顯示 {v} / {t} 話",
            "search_ph": "搜尋標題或職業",
            "sort_newest": "最新優先",
            "sort_oldest": "從第 1 話開始",
            "tab_all": "全部",
            "empty_msg": "找不到符合搜尋或角色條件的集數。",
            "empty_reset": "重設篩選",
            "coming_title": "全新六語同步連載即將上線。",
            "coming_body": (
                "每一話全新故事都會同步推出英文、德文、法文、西文、繁體中文與韓文版。"
            ),
            "read_mark": "已讀",
            "panels_unit": "格",
            "all_strips": "全部集數",
            "mode_full": "長條閱讀",
            "mode_pages": "分頁檢視",
            "copy_link": "複製連結",
            "copied": "已複製",
            "copied_toast": "連結已複製到剪貼簿",
            "share_x": "分享到 X",
            "random_strip": "隨機看一話",
            "action_follow": "追蹤 X {handle} 第一時間追最新繁體中文連載。",
            "prev_strip": "上一話",
            "next_strip": "下一話",
            "ep01_label": "第 01 話",
            "latest_reached": "已是最新一話",
            "more_strips": "更多推薦集數",
            "cast_meta": "9 位固定主角 · 2 隻專屬寵物",
            "cast_h1": "認識九位 Q 版冒險者。",
            "cast_lead": (
                "橫跨部落、聯盟與天裔的九位固定主角，加上小棕熊與虛無行者。"
                "點擊任意角色卡片即可放大查看三視圖設定稿。"
            ),
            "cast_h2": "角色檔案",
            "cast_count": "共 {n} 位角色",
            "cast_filtered": "顯示 {v} / {t} 位角色",
            "faction_all": "全部",
            "faction_horde": "部落",
            "faction_alliance": "聯盟",
            "faction_skyborne": "天裔",
            "ep_count_unit": "登場 {n} 話",
            "view_strips": "查看登場集數",
            "footer_desc": (
                "原創六格魔獸喜劇漫畫繁體中文版。"
                "目前已有 {n} 話可於瀏覽器免費線上閱讀。"
            ),
            "footer_all": "全部漫畫",
            "footer_cast": "角色圖鑑",
            "footer_langs": "切換語言",
            "cta_card_sub": "艾澤拉斯六格原創魔獸喜劇漫畫。",
            "cta_card_follow": "追蹤 X {handle}",
            "cta_card_foot": "瀏覽器免費完整閱讀。",
        },
        cast=_ZH_CAST,
    ),
    "ko": GlobalLocaleConfig(
        code="ko",
        iso_short="KR",
        html_lang="ko",
        og_locale="ko_KR",
        hreflang="ko",
        native_label="한국어",
        region_hint="한국어",
        route_dir="ko",
        data_dir_name="ko",
        ep_prefix="ko",
        site_name="SlopWowToon",
        site_tagline="와우 포에버 6컷 웹툰",
        site_description=(
            "와우 포에버(WoW Forever) 글로벌 실화를 2~2.5등신 SD 고정 9인 캐스트로 "
            "6개국어 동시 연재하는 6컷 웹툰 아카이브입니다."
        ),
        legal_notice=(
            "SlopWowToon은 클래식 아제로스 모험담에서 영감을 얻은 비공식 팬 패러디 웹툰입니다. "
            "모든 에피소드는 익명 각색 창작물이며 Blizzard Entertainment와 무관합니다."
        ),
        x_handle="@slopwowtoon",
        x_profile_url="https://x.com/slopwowtoon",
        x_hashtags="#월드오브워크래프트 #와우포에버 #와우클래식 #웹툰",
        x_location="아제로스",
        x_bio="와우 포에버 6컷 SD 웹툰. 6개국어 동시 연재 아카이브: slopwow.github.io/ko",
        header_kicker="KOREAN EDITION",
        header_line1="와우 포에버 6컷 SD 웹툰.",
        header_line2="9인 SD 캐스트, 순백 분량.",
        ui={
            "skip": "본문 바로가기",
            "nav_strips": "에피소드",
            "nav_cast": "캐스트 도감",
            "nav_random": "랜덤 화",
            "nav_follow": "X 팔로우",
            "lang_aria": "언어 선택",
            "hero_meta_count": "{n}화 공개 · {handle}",
            "hero_meta_soon": "한국어판 · {handle}",
            "hero_h1": "SlopWowToon",
            "hero_lead": "와우 포에버 6컷 SD 웹툰.",
            "cta_latest": "최신 화 보기",
            "cta_cast": "캐스트 도감 보기",
            "cta_en_fallback": "영문판 아카이브 보기",
            "cta_follow": "{handle} 팔로우",
            "archive_h2": "전체 에피소드",
            "archive_count": "총 {t}화 중 {v}화 표시",
            "search_ph": "제목 또는 직업 검색",
            "sort_newest": "최신순",
            "sort_oldest": "1화부터",
            "tab_all": "전체",
            "empty_msg": "검색어 또는 캐스트 조건에 맞는 화가 없습니다.",
            "empty_reset": "필터 초기화",
            "coming_title": "신규 6개국어 동시 연재가 곧 공개됩니다.",
            "coming_body": (
                "신규 와우 포에버 에피소드는 원화 1회 제작 후 영어·독일어·프랑스어·스페인어·번체중문·한국어로 "
                "동시 조판됩니다."
            ),
            "read_mark": "읽음",
            "panels_unit": "컷",
            "all_strips": "전체 목록",
            "mode_full": "통짜 보기",
            "mode_pages": "페이지별",
            "copy_link": "링크 복사",
            "copied": "복사됨",
            "copied_toast": "링크를 클립보드에 복사했습니다",
            "share_x": "X에 공유",
            "random_strip": "랜덤 화 보기",
            "action_follow": "{handle} 팔로우하고 최신 화를 받아보세요.",
            "prev_strip": "이전 화",
            "next_strip": "다음 화",
            "ep01_label": "1화",
            "latest_reached": "최신 화입니다",
            "more_strips": "다른 에피소드 보기",
            "cast_meta": "고정 9인 캐스트 · 동행 펫 2종",
            "cast_h1": "2.5등신 SD 캐스트 도감.",
            "cast_lead": (
                "호드·얼라이언스·스카이본 9인 주연과 아기 곰·공허방랑자 펫 2종입니다. "
                "카드를 클릭하면 3면 턴어라운드 정본을 크게 볼 수 있습니다."
            ),
            "cast_h2": "캐릭터 프로필",
            "cast_count": "총 {n}인",
            "cast_filtered": "총 {t}인 중 {v}인 표시",
            "faction_all": "전체",
            "faction_horde": "호드",
            "faction_alliance": "얼라이언스",
            "faction_skyborne": "스카이본",
            "ep_count_unit": "{n}화 출연",
            "view_strips": "출연 화 보기",
            "footer_desc": "와우 포에버 6컷 SD 웹툰.",
            "footer_all": "전체 에피소드",
            "footer_cast": "캐스트 도감",
            "footer_langs": "언어 선택",
            "cta_card_sub": "와우 포에버 6컷 SD 웹툰.",
            "cta_card_follow": "X에서 {handle} 팔로우",
            "cta_card_foot": "브라우저에서 전편 무료 정주행.",
        },
        cast=_KO_REDDIT_CAST,
    ),
}


# ---------------------------------------------------------------------------
# Anti-Slop Sheet & Ink Language Switcher CSS + JS + HTML Helpers
# ---------------------------------------------------------------------------

LANG_SWITCHER_CSS = """
/* ---------- Editorial Language Switcher (tasteskill 2.5.1 Sheet & Ink) ---------- */
.lang-switcher {
  position: relative;
  display: inline-flex;
  align-items: center;
}

.lang-trigger {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 44px;
  padding: 0 12px;
  border: 1px solid rgba(20, 20, 20, 0.22);
  border-radius: var(--r-ctrl, 4px);
  background: #ffffff;
  color: var(--ink, #141414);
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0.02em;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.15s ease, border-color 0.15s ease, transform 0.15s ease;
}

.lang-trigger:hover {
  background: var(--surface, #f5f5f3);
  border-color: var(--ink, #141414);
}

.lang-trigger:active {
  transform: translateY(1px);
}

.lang-trigger[aria-expanded="true"] {
  border-color: var(--ink, #141414);
  background: var(--surface, #f5f5f3);
}

.lang-chevron {
  transition: transform 0.16s ease;
}

.lang-trigger[aria-expanded="true"] .lang-chevron {
  transform: rotate(180deg);
}

.lang-menu {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  min-width: 210px;
  max-width: calc(100vw - 24px);
  background: #ffffff;
  border: 1.5px solid var(--ink, #141414);
  border-radius: var(--r-ctrl, 4px);
  box-shadow: 0 12px 28px rgba(20, 20, 20, 0.08);
  padding: 6px;
  z-index: 60;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.lang-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 44px;
  padding: 0 12px;
  border-radius: 3px;
  color: var(--ink, #141414);
  text-decoration: none;
  font-family: var(--font-body, sans-serif);
  font-size: 14px;
  font-weight: 500;
  transition: background-color 0.14s ease;
}

.lang-option:hover {
  background: var(--surface, #f5f5f3);
}

.lang-option[aria-current="true"] {
  background: var(--ink, #141414);
  color: #ffffff;
}

.lang-opt-left {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.lang-opt-code {
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.04em;
  opacity: 0.72;
  min-width: 22px;
}

.lang-option[aria-current="true"] .lang-opt-code {
  opacity: 0.9;
}

.lang-opt-region {
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 11px;
  color: var(--muted, #5c5f66);
}

.lang-option[aria-current="true"] .lang-opt-region {
  color: rgba(255, 255, 255, 0.72);
}

.footer-lang-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
  padding-top: 20px;
  margin-top: 20px;
  border-top: 1px solid rgba(255, 255, 255, 0.14);
  font-size: 13px;
}

.footer-lang-label {
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 12px;
  color: rgba(255, 255, 255, 0.56);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.footer-lang-link {
  color: rgba(255, 255, 255, 0.78);
  padding: 6px 2px;
  transition: color 0.14s ease;
}

.footer-lang-link:hover,
.footer-lang-link[aria-current="true"] {
  color: #ffffff;
  text-decoration: underline;
  text-underline-offset: 4px;
}

.coming-soon-panel {
  border: 1.5px solid var(--ink, #141414);
  border-radius: var(--r-panel, 2px);
  background: var(--surface, #f5f5f3);
  padding: 40px 36px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  max-width: 720px;
}

.coming-soon-panel h3 {
  margin: 0;
  font-family: var(--font-display, sans-serif);
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.025em;
  color: var(--ink, #141414);
}

.coming-soon-panel p {
  margin: 0;
  font-size: 15px;
  line-height: 1.65;
  color: var(--muted, #5c5f66);
}

.sub-badge {
  display: inline-block;
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 12px;
  color: var(--accent, #1a4be0);
  margin-left: 8px;
}

@media (max-width: 680px) {
  .lang-trigger {
    min-height: 36px;
    padding: 0 9px;
    font-size: 12px;
  }
  .coming-soon-panel {
    padding: 26px 20px;
  }
}
"""

LANG_SWITCHER_JS = r"""
  function initLangSwitcher() {
    document.querySelectorAll(".lang-switcher").forEach(function (root) {
      var btn = root.querySelector(".lang-trigger");
      var menu = root.querySelector(".lang-menu");
      if (!btn || !menu) return;
      function closeMenu() {
        btn.setAttribute("aria-expanded", "false");
        menu.hidden = true;
      }
      function openMenu() {
        btn.setAttribute("aria-expanded", "true");
        menu.hidden = false;
      }
      btn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        if (menu.hidden) openMenu();
        else closeMenu();
      });
      menu.querySelectorAll("a[data-locale]").forEach(function (link) {
        link.addEventListener("click", function () {
          try {
            window.localStorage.setItem("slopwow_pref_lang_v1", link.getAttribute("data-locale") || "");
          } catch (e) {}
        });
      });
      document.addEventListener("click", function (ev) {
        if (!menu.hidden && !root.contains(ev.target)) closeMenu();
      });
      document.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape" && !menu.hidden) {
          closeMenu();
          btn.focus();
        }
      });
    });
  }
"""

_GLOBE_SVG = (
    '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/>'
    '<path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>'
    "</svg>"
)

_CHEVRON_SVG = (
    '<svg class="lang-chevron" width="12" height="12" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<polyline points="6 9 12 15 18 9"/></svg>'
)


def render_lang_switcher_html(
    current_code: str,
    root_to_site: str,
    *,
    page_kind: str = "index",
    sibling_episode_urls: Mapping[str, str] | None = None,
    aria_label: str = "Select language",
) -> str:
    """Render an accessible Sheet & Ink language dropdown switcher for any locale page."""
    cur = GLOBAL_LOCALES.get(current_code, GLOBAL_LOCALES["en"])
    siblings = sibling_episode_urls or {}
    options: list[str] = []

    for code in GLOBAL_LOCALE_ORDER:
        loc = GLOBAL_LOCALES[code]
        if page_kind == "episode" and code in siblings:
            href = f"{root_to_site}{siblings[code]}"
        elif page_kind in ("cast", "stickers", "about", "privacy"):
            href = f"{root_to_site}{loc.route_dir}/{page_kind}.html"
        else:
            href = f"{root_to_site}{loc.route_dir}/index.html"

        is_cur = code == current_code
        cur_attr = ' aria-current="true"' if is_cur else ""
        options.append(
            f'<a class="lang-option" href="{html.escape(href)}" data-locale="{html.escape(code)}"{cur_attr}>'
            f'<span class="lang-opt-left">'
            f'<span class="lang-opt-code">{html.escape(loc.iso_short)}</span>'
            f'<span>{html.escape(loc.native_label)}</span>'
            f"</span>"
            f'<span class="lang-opt-region">{html.escape(loc.region_hint)}</span>'
            f"</a>"
        )

    return (
        f'<div class="lang-switcher">'
        f'<button type="button" class="lang-trigger" aria-haspopup="true" aria-expanded="false" '
        f'aria-label="{html.escape(aria_label)}">'
        f"{_GLOBE_SVG}"
        f"<span>{html.escape(cur.iso_short)}</span>"
        f"{_CHEVRON_SVG}"
        f"</button>"
        f'<div class="lang-menu" role="menu" hidden>{"".join(options)}</div>'
        f"</div>"
    )


def render_footer_lang_bar_html(
    current_code: str,
    root_to_site: str,
    *,
    label: str = "Languages",
    page_kind: str = "index",
    sibling_episode_urls: Mapping[str, str] | None = None,
) -> str:
    """Render a crisp monochrome language links bar inside the inverted footer."""
    siblings = sibling_episode_urls or {}
    links: list[str] = []
    for code in GLOBAL_LOCALE_ORDER:
        loc = GLOBAL_LOCALES[code]
        if page_kind == "episode" and code in siblings:
            href = f"{root_to_site}{siblings[code]}"
        elif page_kind in ("cast", "stickers", "about", "privacy"):
            href = f"{root_to_site}{loc.route_dir}/{page_kind}.html"
        else:
            href = f"{root_to_site}{loc.route_dir}/index.html"
        cur_attr = ' aria-current="true"' if code == current_code else ""
        links.append(
            f'<a class="footer-lang-link" href="{html.escape(href)}"{cur_attr}>'
            f"{html.escape(loc.native_label)} ({html.escape(loc.iso_short)})</a>"
        )
    return (
        f'<div class="footer-lang-bar" aria-label="{html.escape(label)}">'
        f'<span class="footer-lang-label">{html.escape(label)}</span>'
        f'{"".join(links)}'
        f"</div>"
    )


def render_hreflang_links(
    base_url: str,
    *,
    page_kind: str = "index",
    sibling_episode_urls: Mapping[str, str] | None = None,
) -> str:
    """Emit `<link rel="alternate" hreflang="...">` SEO tags for all 5 global locales."""
    clean_base = (base_url or "").strip().rstrip("/")
    if not clean_base:
        return ""
    siblings = sibling_episode_urls or {}
    lines: list[str] = []
    for code in GLOBAL_LOCALE_ORDER:
        loc = GLOBAL_LOCALES[code]
        if page_kind == "episode":
            if code not in siblings:
                continue
            rel_path = siblings[code]
        elif page_kind in ("cast", "stickers", "about", "privacy"):
            rel_path = f"{loc.route_dir}/{page_kind}.html"
        else:
            rel_path = f"{loc.route_dir}/"
        url = f"{clean_base}/{rel_path.lstrip('/')}"
        lines.append(f'  <link rel="alternate" hreflang="{loc.hreflang}" href="{html.escape(url)}">')

    if page_kind == "episode":
        default_rel = siblings.get("en")
        if default_rel:
            lines.append(
                f'  <link rel="alternate" hreflang="x-default" href="{html.escape(clean_base + "/" + default_rel.lstrip("/"))}">'
            )
    elif page_kind in ("cast", "stickers", "about", "privacy"):
        lines.append(f'  <link rel="alternate" hreflang="x-default" href="{html.escape(clean_base + "/en/" + page_kind + ".html")}">')
    else:
        lines.append(f'  <link rel="alternate" hreflang="x-default" href="{html.escape(clean_base + "/en/")}">')

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Record Persistence & 5-Language Simultaneous Composer
# ---------------------------------------------------------------------------

def load_global_episodes(episodes_json: Path) -> list[GlobalEpisodeRecord]:
    episodes_json = Path(episodes_json)
    if not episodes_json.exists():
        return []
    raw = episodes_json.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    payload = json.loads(raw)
    items = payload.get("episodes", []) if isinstance(payload, dict) else payload
    records = [GlobalEpisodeRecord.model_validate(item) for item in items]
    records.sort(key=lambda r: (r.episode_number, r.episode_id))
    return records


def save_global_episodes(episodes_json: Path, records: Sequence[GlobalEpisodeRecord]) -> None:
    import time

    ordered = sorted(records, key=lambda r: (r.episode_number, r.episode_id))
    episodes_json = Path(episodes_json)
    episodes_json.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps([r.model_dump(mode="json") for r in ordered], ensure_ascii=False, indent=2) + "\n"
    tmp_path = episodes_json.with_suffix(episodes_json.suffix + ".tmp")
    last_err: OSError | None = None
    for attempt in range(5):
        try:
            tmp_path.write_text(payload, encoding="utf-8")
            tmp_path.replace(episodes_json)
            return
        except OSError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    raise last_err if last_err is not None else OSError(f"Failed to save {episodes_json}")


def build_story_key_map(data_root: Path) -> dict[str, dict[str, str]]:
    """Build `{story_key: {locale_code: '<route_dir>/episodes/<episode_id>.html'}}` across all 5 locales."""
    story_map: dict[str, dict[str, str]] = {}
    for code in GLOBAL_LOCALE_ORDER:
        loc = GLOBAL_LOCALES[code]
        ep_json = data_root / loc.data_dir_name / "episodes.json"
        if not ep_json.exists():
            continue
        for rec in load_global_episodes(ep_json):
            if rec.story_key:
                story_map.setdefault(rec.story_key, {})[code] = f"{loc.route_dir}/episodes/{rec.episode_id}.html"
    return story_map


def resolve_locale_cast(raw_name: str, locale_code: str) -> tuple[CastMember | None, LocaleCastText | None]:
    loc = GLOBAL_LOCALES[locale_code]
    cleaned = (raw_name or "").strip()
    if not cleaned:
        return None, None
    member = resolve_cast_member(cleaned)
    if member is not None and member.id in loc.cast:
        return member, loc.cast[member.id]
    low = cleaned.lower()
    if low in loc.cast:
        m = next((c for c in CAST_BIBLE if c.id == low), None)
        return m, loc.cast[low]
    for cid, ctext in loc.cast.items():
        if ctext.name.lower() == low:
            m = next((c for c in CAST_BIBLE if c.id == cid), None)
            return m, ctext
    return member, None


def compose_locale_episode(
    locale_code: str,
    script: EpisodeScript,
    raw_cut_paths: Mapping[int, Path | str],
    output_dir: Path,
    *,
    episode_id: str,
    created_at: str,
    story_key: str = "",
    subreddit: str = "",
    x_hook: str = "",
    project_root: Path | None = None,
    compact_jpg_pages: bool = True,
) -> tuple[GlobalEpisodeRecord, ComposeResult]:
    """Compose one localized episode (`de`, `fr`, `es`, `zh`, `ko`, or `en`) from shared clean cuts."""
    if locale_code == "ko_reddit":
        locale_code = "ko"
    loc = GLOBAL_LOCALES[locale_code]
    preset = LOCALE_COMPOSER_PRESETS[locale_code]
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    root = Path(project_root) if project_root else out_dir.parents[3]

    (out_dir / "script.json").write_text(
        json.dumps(script.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    result = compose_episode(
        script,
        raw_cut_paths,
        out_dir,
        watermark_url=preset["default_url"],
        lang=locale_code,
    )

    # Convert page_*.png -> crisp Q90 page_*.jpg (~70% smaller for GitHub Pages 1 GB headroom)
    page_paths_final: list[Path] = []
    if compact_jpg_pages:
        for p_png in result.page_paths:
            p_jpg = p_png.with_suffix(".jpg")
            with Image.open(p_png) as im:
                im.convert("RGB").save(p_jpg, format="JPEG", quality=90, optimize=True)
            p_png.unlink(missing_ok=True)
            page_paths_final.append(p_jpg)
        # Drop redundant raw backup to keep git & site/ lean
        (out_dir / "episode_full_raw.jpg").unlink(missing_ok=True)
    else:
        page_paths_final = list(result.page_paths)

    cast_names: list[str] = []
    for cut in sorted(script.cuts, key=lambda c: c.cut_index):
        for raw_c in cut.characters:
            if locale_code == "en":
                from wow_sloptoon.en_edition import resolve_en_cast_profile
                _, prof = resolve_en_cast_profile(raw_c)
                cname = prof.name if prof else raw_c
            else:
                _, prof = resolve_locale_cast(raw_c, locale_code)
                cname = prof.name if prof else raw_c
            if cname not in cast_names:
                cast_names.append(cname)

    def _rel(p: Path) -> str:
        try:
            return p.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return p.as_posix()

    record = GlobalEpisodeRecord(
        episode_id=episode_id,
        episode_number=script.episode_number,
        story_key=story_key,
        subreddit=subreddit,
        title=script.source_title,
        subtitle=script.subtitle,
        created_at=created_at,
        cut_count=len(script.cuts),
        cast_used=cast_names,
        full_image_rel=_rel(result.full_image_path),
        thumb_image_rel=_rel(result.thumb_path),
        page_images_rel=[_rel(p) for p in page_paths_final],
        x_hook=x_hook or f"EP.{script.episode_number}: {script.source_title}",
    )
    (out_dir / "record.json").write_text(
        json.dumps(record.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return record, result


def compose_multilingual_episode(
    raw_cut_paths: Mapping[int, Path | str],
    scripts_by_locale: Mapping[str, EpisodeScript],
    *,
    project_root: Path,
    story_key: str,
    subreddit: str = "",
    created_at: str,
    x_hooks_by_locale: Mapping[str, str] | None = None,
    episode_ids_by_locale: Mapping[str, str] | None = None,
    audit_scripts: bool = True,
    allow_partial: bool = False,
    compact_jpg_pages: bool = True,
) -> dict[str, GlobalEpisodeRecord]:
    """Atomically compose ONE 4~7 cut episode simultaneously across all 6 languages (1 draw -> 6 locales).

    Enforces pre-flight parity (non-empty `story_key`, all 6 locales unless `allow_partial=True`,
    identical `episode_number`, `cut_count`, and `wordless` indices), stages all outputs into
    temporary folders, validates `passed == True`, `total_overlap_px == 0`, and
    `total_tooltip_overlap_px == 0` across every locale, and commits directories + `episodes.json`
    only after all locales succeed (zero half-written desynchronized state on failure).
    """
    root = Path(project_root)
    clean_key = (story_key or "").strip()
    if not clean_key:
        raise ValueError("story_key must be non-empty for synchronized multilingual composition.")
    if not scripts_by_locale:
        raise ValueError("scripts_by_locale cannot be empty.")

    unknown = [c for c in scripts_by_locale if c not in GLOBAL_LOCALES]
    if unknown:
        raise ValueError(f"Unsupported locale(s): {unknown!r}")
    if not allow_partial:
        missing = [c for c in GLOBAL_LOCALE_ORDER if c not in scripts_by_locale]
        if missing:
            raise ValueError(
                f"All 6 global locales are required for parity (missing: {missing}); "
                "pass allow_partial=True only for isolated tests."
            )

    # Pre-flight cross-locale structural parity + script audits before touching disk
    ref_code, ref_script = next(iter(scripts_by_locale.items()))
    ref_num = ref_script.episode_number
    ref_cut_count = len(ref_script.cuts)
    ref_wordless = [c.cut_index for c in sorted(ref_script.cuts, key=lambda x: x.cut_index) if c.wordless]

    for code, script in scripts_by_locale.items():
        if script.episode_number != ref_num:
            raise ValueError(
                f"Cross-locale episode_number mismatch: [{code}]={script.episode_number} != [{ref_code}]={ref_num}."
            )
        if len(script.cuts) != ref_cut_count:
            raise ValueError(
                f"Cross-locale cut_count mismatch: [{code}]={len(script.cuts)} != [{ref_code}]={ref_cut_count}."
            )
        cur_wordless = [c.cut_index for c in sorted(script.cuts, key=lambda x: x.cut_index) if c.wordless]
        if cur_wordless != ref_wordless:
            raise ValueError(
                f"Cross-locale wordless cut mismatch: [{code}]={cur_wordless} != [{ref_code}]={ref_wordless}."
            )
        if audit_scripts:
            script_audit = audit_global_script(script, locale_code=code)
            if not script_audit["passed"]:
                raise ValueError(
                    f"[{code}] global script audit failed before compose: "
                    + "; ".join(script_audit["errors"])
                )

    hooks = x_hooks_by_locale or {}
    ep_ids = episode_ids_by_locale or {}
    staged: list[tuple[str, str, Path, Path, GlobalEpisodeRecord]] = []

    try:
        # Phase 1: Stage and audit all locales before touching any live episode directory or index
        for code, script in scripts_by_locale.items():
            loc = GLOBAL_LOCALES[code]
            ep_id = ep_ids.get(code) or f"{loc.ep_prefix}{script.episode_number:03d}"
            final_dir = root / "data" / loc.data_dir_name / "episodes" / ep_id
            stage_dir = final_dir.parent / f".stage_{ep_id}"
            if stage_dir.exists():
                shutil.rmtree(stage_dir)

            rec, _ = compose_locale_episode(
                code,
                script,
                raw_cut_paths,
                stage_dir,
                episode_id=ep_id,
                created_at=created_at,
                story_key=clean_key,
                subreddit=subreddit,
                x_hook=hooks.get(code, ""),
                project_root=root,
                compact_jpg_pages=compact_jpg_pages,
            )
            audit = json.loads((stage_dir / "audit.json").read_text(encoding="utf-8"))
            if (
                not audit.get("passed")
                or audit.get("total_overlap_px", 1) != 0
                or audit.get("total_tooltip_overlap_px", 1) != 0
            ):
                raise ValueError(
                    f"[{code}/{ep_id}] overlap audit failed: "
                    f"passed={audit.get('passed')}, bubble={audit.get('total_overlap_px')}, "
                    f"tooltip={audit.get('total_tooltip_overlap_px')}"
                )

            # Rewrite relative image paths from .stage_<ep_id> -> final <ep_id>
            stage_seg = f"/.stage_{ep_id}/"
            final_seg = f"/{ep_id}/"
            final_rec = rec.model_copy(
                update={
                    "full_image_rel": rec.full_image_rel.replace(stage_seg, final_seg),
                    "thumb_image_rel": rec.thumb_image_rel.replace(stage_seg, final_seg),
                    "page_images_rel": [p.replace(stage_seg, final_seg) for p in rec.page_images_rel],
                }
            )
            (stage_dir / "record.json").write_text(
                json.dumps(final_rec.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            staged.append((code, ep_id, stage_dir, final_dir, final_rec))

        # Phase 2: All locales passed -> commit directories and episodes.json indexes
        out_records: dict[str, GlobalEpisodeRecord] = {}
        for code, ep_id, stage_dir, final_dir, final_rec in staged:
            loc = GLOBAL_LOCALES[code]
            backup_dir = final_dir.parent / f".bak_{ep_id}"
            if backup_dir.exists():
                shutil.rmtree(backup_dir)
            if final_dir.exists():
                final_dir.rename(backup_dir)
            try:
                stage_dir.rename(final_dir)
            except Exception:
                if backup_dir.exists() and not final_dir.exists():
                    backup_dir.rename(final_dir)
                raise
            finally:
                if backup_dir.exists():
                    shutil.rmtree(backup_dir, ignore_errors=True)

            idx_json = root / "data" / loc.data_dir_name / "episodes.json"
            existing = {r.episode_id: r for r in load_global_episodes(idx_json)}
            existing[ep_id] = final_rec
            save_global_episodes(idx_json, list(existing.values()))
            out_records[code] = final_rec

        return out_records
    finally:
        for _, _, stage_dir, _, _ in staged:
            if stage_dir.exists():
                shutil.rmtree(stage_dir, ignore_errors=True)
        for code, script in scripts_by_locale.items():
            loc = GLOBAL_LOCALES[code]
            ep_id = ep_ids.get(code) or f"{loc.ep_prefix}{script.episode_number:03d}"
            leftover = root / "data" / loc.data_dir_name / "episodes" / f".stage_{ep_id}"
            if leftover.exists():
                shutil.rmtree(leftover, ignore_errors=True)


# ---------------------------------------------------------------------------
# Static Site Builder for Non-EN Global Editions (`de`, `fr`, `es`, `reddit`)
# ---------------------------------------------------------------------------

def _copy_if_diff(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        if dst.exists() and src.resolve() == dst.resolve():
            return
    except OSError:
        pass
    shutil.copy2(src, dst)


def _hash_qs(path: Path) -> str:
    try:
        if path.exists() and path.is_file():
            return f"?v={hashlib.sha256(path.read_bytes()).hexdigest()[:8]}"
    except OSError:
        pass
    return ""


def _safe_json(obj: Any) -> str:
    return (
        json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _format_date(raw: str) -> str:
    s = (raw or "").strip()
    if len(s) >= 10 and s[4:5] == "-" and s[7:8] == "-":
        return s[:10]
    return s or "2026-12-07"


def _locale_head_assets(loc: GlobalLocaleConfig, root_to_site: str, en_css_qs: str, *, ads_head: str = "") -> str:
    if loc.html_lang == "ko":
        font_link = '  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Mona+Sans:wght@400;500;600;700&family=Noto+Sans+KR:wght@400;500;700&family=Geist+Mono:wght@400;500&display=swap">'
        cjk_override = '\n  <style>html,body{font-family:"Mona Sans","Noto Sans KR",-apple-system,sans-serif;word-break:keep-all;}</style>'
    elif loc.html_lang.startswith("zh"):
        font_link = '  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Mona+Sans:wght@400;500;600;700&family=Noto+Sans+TC:wght@400;500;700&family=Geist+Mono:wght@400;500&display=swap">'
        cjk_override = '\n  <style>html,body{font-family:"Mona Sans","Noto Sans TC","Microsoft JhengHei",sans-serif;}</style>'
    else:
        font_link = '  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Mona+Sans:wght@400;500;600;700&family=Geist+Mono:wght@400;500&display=swap">'
        cjk_override = ""
    lines = [
        '  <meta name="theme-color" content="#ffffff">',
        '  <meta name="page-type" content="product">',
        '  <meta name="site-kind" content="other">',
        f'  <link rel="icon" href="{root_to_site}assets/favicon.svg" type="image/svg+xml">',
        '  <link rel="preconnect" href="https://fonts.googleapis.com">',
        '  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
        font_link,
        f'  <link rel="stylesheet" href="{root_to_site}en/assets/en_style.css{en_css_qs}">{cjk_override}',
    ]
    if ads_head:
        lines.append(ads_head)
    return "\n".join(lines)


def _locale_social_meta(
    loc: GlobalLocaleConfig,
    *,
    title: str,
    description: str,
    og_type: str,
    path_from_site_root: str,
    image_rel_from_site_root: str,
    base_url: str,
    root_to_site: str,
    page_kind: str = "index",
    sibling_episode_urls: Mapping[str, str] | None = None,
) -> str:
    clean_base = (base_url or "").strip().rstrip("/")
    page_url = f"{clean_base}/{path_from_site_root.lstrip('/')}" if clean_base else path_from_site_root
    img_clean = image_rel_from_site_root.split("?", 1)[0].lstrip("/")
    img_url = f"{clean_base}/{img_clean}" if clean_base else f"{root_to_site}{img_clean}"
    lines = [
        f'  <meta name="description" content="{html.escape(description)}">',
        f'  <meta property="og:site_name" content="{html.escape(loc.site_name)}">',
        f'  <meta property="og:locale" content="{html.escape(loc.og_locale)}">',
        f'  <meta property="og:type" content="{html.escape(og_type)}">',
        f'  <meta property="og:title" content="{html.escape(title)}">',
        f'  <meta property="og:description" content="{html.escape(description)}">',
        f'  <meta property="og:url" content="{html.escape(page_url)}">',
        f'  <meta property="og:image" content="{html.escape(img_url)}">',
        '  <meta name="twitter:card" content="summary_large_image">',
        f'  <meta name="twitter:site" content="{html.escape(loc.x_handle)}">',
        f'  <meta name="twitter:creator" content="{html.escape(loc.x_handle)}">',
        f'  <meta name="twitter:title" content="{html.escape(title)}">',
        f'  <meta name="twitter:description" content="{html.escape(description)}">',
        f'  <meta name="twitter:image" content="{html.escape(img_url)}">',
    ]
    if clean_base:
        lines.append(f'  <link rel="canonical" href="{html.escape(page_url)}">')
    hreflangs = render_hreflang_links(
        base_url,
        page_kind=page_kind,
        sibling_episode_urls=sibling_episode_urls,
    )
    if hreflangs:
        lines.append(hreflangs)
    return "\n".join(lines)


def _locale_nav(
    loc: GlobalLocaleConfig,
    *,
    active: str,
    root_to_loc: str,
    root_to_site: str,
    has_episodes: bool,
    sibling_episode_urls: Mapping[str, str] | None = None,
) -> str:
    ui = loc.ui
    st_ui = STICKERS_UI.get(loc.code, STICKERS_UI["en"])
    home_curr = ' aria-current="page"' if active == "home" else ""
    stickers_curr = ' aria-current="page"' if active == "stickers" else ""
    cast_curr = ' aria-current="page"' if active == "cast" else ""
    random_btn = (
        f'<button type="button" class="en-nav-link en-nav-random js-random-ep">{html.escape(ui["nav_random"])}</button>'
        if has_episodes
        else ""
    )
    switcher = render_lang_switcher_html(
        loc.code,
        root_to_site,
        page_kind=(active if active in ("episode", "cast", "stickers", "about", "privacy") else "index"),
        sibling_episode_urls=sibling_episode_urls,
        aria_label=ui["lang_aria"],
    )
    return f"""
    <header class="en-nav">
      <div class="wrap en-nav-inner">
        <a class="skip-link" href="#main-content">{html.escape(ui['skip'])}</a>
        <a class="en-brand" href="{root_to_loc}index.html">{html.escape(loc.site_name)}</a>
        <nav class="en-nav-links" aria-label="Primary navigation">
          <a class="en-nav-link" href="{root_to_loc}index.html"{home_curr}>{html.escape(ui['nav_strips'])}</a>
          <a class="en-nav-link" href="{root_to_loc}stickers.html"{stickers_curr}>{html.escape(st_ui['nav_label'])}</a>
          <a class="en-nav-link" href="{root_to_loc}cast.html"{cast_curr}>{html.escape(ui['nav_cast'])}</a>
          {random_btn}
          {switcher}
          <a class="btn btn-primary en-nav-follow" href="{html.escape(loc.x_profile_url)}" target="_blank" rel="noopener noreferrer">{html.escape(ui['nav_follow'])}</a>
        </nav>
      </div>
    </header>
    """.strip()


def _locale_footer(
    loc: GlobalLocaleConfig,
    total_episodes: int,
    root_to_loc: str,
    root_to_site: str,
    *,
    page_kind: str = "index",
    sibling_episode_urls: Mapping[str, str] | None = None,
) -> str:
    ui = loc.ui
    desc = ui["footer_desc"].format(n=total_episodes)
    lang_bar = render_footer_lang_bar_html(
        loc.code,
        root_to_site,
        label=ui["footer_langs"],
        page_kind=page_kind,
        sibling_episode_urls=sibling_episode_urls,
    )
    p_copy = POLICY_COPY.get(loc.code, POLICY_COPY["en"])
    st_ui = STICKERS_UI.get(loc.code, STICKERS_UI["en"])
    return f"""
    <footer class="en-footer">
      <div class="wrap">
        <div class="footer-top">
          <div>
            <p class="footer-brand">{html.escape(loc.site_name)}</p>
          </div>
          <div class="footer-links">
            <a href="{root_to_loc}index.html">{html.escape(ui['footer_all'])}</a>
            <a href="{root_to_loc}stickers.html">{html.escape(st_ui['footer_label'])}</a>
            <a href="{root_to_loc}cast.html">{html.escape(ui['footer_cast'])}</a>
            <a href="{root_to_loc}about.html">{html.escape(p_copy['about_link'])}</a>
            <a href="{root_to_loc}privacy.html">{html.escape(p_copy['privacy_link'])}</a>
            <a href="{html.escape(loc.x_profile_url)}" target="_blank" rel="noopener noreferrer">X ({html.escape(loc.x_handle)})</a>
          </div>
        </div>
        {lang_bar}
        <div class="footer-legal">
          <p>{html.escape(loc.legal_notice)}</p>
        </div>
      </div>
    </footer>
    <div id="toast" class="toast" role="status" aria-live="polite" hidden></div>
    """.strip()


def _locale_episode_card(
    loc: GlobalLocaleConfig,
    ep: dict[str, Any],
    *,
    root_to_loc: str = "",
    include_filter_attrs: bool = False,
) -> str:
    ui = loc.ui
    id_attr = f'\n              data-id="{html.escape(ep["episode_id"])}"'
    filter_attrs = id_attr
    if include_filter_attrs:
        filter_attrs = (
            f"{id_attr}"
            f'\n              data-num="{ep["episode_number"]}"'
            f'\n              data-title="{html.escape(ep["title"].lower())}"'
            f'\n              data-sub="{html.escape(ep["subtitle"].lower())}"'
            f'\n              data-cast="{html.escape("|".join(ep["cast_used"]))}"'
        )
    href = f"{root_to_loc}episodes/{html.escape(ep['episode_id'])}.html"
    cast_text = " · ".join(ep["cast_used"])
    return f"""
            <article class="strip-card"{filter_attrs}>
              <a class="strip-card-link" href="{href}">
                <div class="strip-thumb-box">
                  <img src="{root_to_loc}{html.escape(ep['thumb_image'])}" alt="EP.{ep['episode_number']:02d} {html.escape(ep['title'])}" width="800" height="600" loading="lazy" decoding="async">
                </div>
                <div class="strip-body">
                  <div class="strip-meta">
                    <span>EP.{ep['episode_number']:02d} · {ep['cut_count']} {html.escape(ui['panels_unit'])}</span>
                    <span class="strip-read-mark" hidden>{html.escape(ui['read_mark'])}</span>
                  </div>
                  <h3 class="strip-title">{html.escape(ep['title'])}</h3>
                  <p class="strip-sub">{html.escape(ep['subtitle'])}</p>
                  <div class="strip-cast-line">{html.escape(cast_text)}</div>
                </div>
              </a>
            </article>
            """


def build_single_locale_site(
    locale_code: str,
    data_root: Path,
    site_dir: Path,
    *,
    portraits: Mapping[str, str],
    turnarounds: Mapping[str, str],
    companion_turnarounds: Mapping[str, str],
    story_key_map: Mapping[str, Mapping[str, str]],
    archive_base_url: str = DEFAULT_ARCHIVE_BASE_URL,
    reaction_pack_data: Mapping[str, Any] | None = None,
) -> list[str]:
    """Build one non-EN global static archive (`site/de/`, `site/fr/`, `site/es/`, `site/reddit/`)."""
    loc = GLOBAL_LOCALES[locale_code]
    ui = loc.ui
    site_dir = Path(site_dir)
    data_root = Path(data_root)
    project_root = data_root.parent
    clean_base = (archive_base_url or "").strip().rstrip("/")
    canonical_base = clean_base or DEFAULT_ARCHIVE_BASE_URL

    ep_json = data_root / loc.data_dir_name / "episodes.json"
    records = load_global_episodes(ep_json) if ep_json.exists() else []

    loc_root = site_dir / loc.route_dir
    loc_ep_assets = loc_root / "assets" / "episodes"
    loc_ep_html = loc_root / "episodes"
    loc_data_dir = loc_root / "data"
    for d in (loc_root, loc_ep_assets, loc_ep_html, loc_data_dir):
        d.mkdir(parents=True, exist_ok=True)

    en_css_path = site_dir / "en" / "assets" / "en_style.css"
    en_js_path = site_dir / "en" / "assets" / "en_app.js"
    en_css_qs = _hash_qs(en_css_path)
    en_js_qs = _hash_qs(en_js_path)

    ads_cfg = load_ads_config(data_root)
    ads_head = render_ads_head_tags(ads_cfg)
    p_copy = POLICY_COPY.get(loc.code, POLICY_COPY["en"])
    ad_archive_html = render_ad_slot_html("archive_bottom", ads_cfg, label=p_copy["ad_label"])
    ad_reader_html = render_ad_slot_html("reader_bottom", ads_cfg, label=p_copy["ad_label"])

    # Reuse showcase panels already synced in `site/en/assets/showcase/` (zero image duplication!)
    hero_dice_rel = "../en/assets/showcase/hero_dice.jpg"
    hero_pala_rel = "../en/assets/showcase/hero_paladin.jpg"
    hero_mage_rel = "../en/assets/showcase/hero_mage.png"
    hero_warlock_rel = "../en/assets/showcase/hero_warlock.png"
    og_rel_from_site = "en/assets/branding/og_card_1200x630.png"
    loc_og_src = project_root / "assets" / "x_branding" / loc.code / "og_card_1200x630.png"
    if loc_og_src.exists():
        og_dst = loc_root / "assets" / "branding" / "og_card_1200x630.png"
        _copy_if_diff(loc_og_src, og_dst)
        og_rel_from_site = f"{loc.route_dir}/assets/branding/og_card_1200x630.png"

    valid_ids = {r.episode_id for r in records}
    for stale in loc_ep_assets.iterdir():
        if stale.is_dir() and stale.name not in valid_ids:
            shutil.rmtree(stale, ignore_errors=True)

    site_episodes: list[dict[str, Any]] = []
    ep_counts: dict[str, int] = {}

    for rec in records:
        dst_dir = loc_ep_assets / rec.episode_id
        dst_dir.mkdir(parents=True, exist_ok=True)
        expected: set[str] = set()

        full_src = project_root / rec.full_image_rel
        full_dst = dst_dir / "episode_full.jpg"
        if full_src.exists():
            _copy_if_diff(full_src, full_dst)
            expected.add(full_dst.name)

        thumb_src = project_root / rec.thumb_image_rel
        thumb_dst = dst_dir / "thumb.jpg"
        if thumb_src.exists():
            _copy_if_diff(thumb_src, thumb_dst)
            expected.add(thumb_dst.name)

        page_rels: list[str] = []
        for p_idx, p_rel in enumerate(rec.page_images_rel, start=1):
            p_src = project_root / p_rel
            if p_src.exists():
                p_name = f"page_{p_idx}{p_src.suffix.lower() or '.jpg'}"
                p_dst = dst_dir / p_name
                _copy_if_diff(p_src, p_dst)
                expected.add(p_name)
                page_rels.append(f"assets/episodes/{rec.episode_id}/{p_name}{_hash_qs(p_dst)}")

        for stale_f in dst_dir.iterdir():
            if stale_f.is_file() and stale_f.name not in expected:
                stale_f.unlink(missing_ok=True)

        cast_chips: list[dict[str, str]] = []
        norm_cast: list[str] = []
        for raw_c in rec.cast_used:
            member, prof = resolve_locale_cast(raw_c, locale_code)
            cname = prof.name if prof else raw_c
            if cname not in norm_cast:
                norm_cast.append(cname)
                ep_counts[cname] = ep_counts.get(cname, 0) + 1
                cast_chips.append({
                    "id": member.id if member else "",
                    "name": cname,
                    "color": member.color_hex if member else "#141414",
                })

        site_episodes.append({
            "episode_id": rec.episode_id,
            "episode_number": rec.episode_number,
            "story_key": rec.story_key,
            "subreddit": rec.subreddit,
            "title": rec.title,
            "subtitle": rec.subtitle,
            "created_at": rec.created_at,
            "date_short": _format_date(rec.created_at),
            "cut_count": rec.cut_count,
            "cast_used": norm_cast,
            "cast_chips": cast_chips,
            "full_image": f"assets/episodes/{rec.episode_id}/episode_full.jpg{_hash_qs(full_dst)}",
            "thumb_image": f"assets/episodes/{rec.episode_id}/thumb.jpg{_hash_qs(thumb_dst)}",
            "page_images": page_rels,
            "x_hook": rec.x_hook,
            "canonical_url": f"{canonical_base}/{loc.route_dir}/episodes/{rec.episode_id}.html",
        })

    (loc_data_dir / "episodes.json").write_text(
        json.dumps(site_episodes, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    cast_payload: list[dict[str, Any]] = []
    for member in CAST_BIBLE:
        prof = loc.cast[member.id]
        cast_payload.append({
            "id": member.id,
            "name": prof.name,
            "race": prof.race,
            "wow_class": prof.wow_class,
            "faction": member.faction,
            "faction_label": prof.faction_label,
            "role_tag": prof.role_tag,
            "color_hex": member.color_hex,
            "personality": prof.personality,
            "tags": list(prof.tags),
            "portrait": portraits.get(member.id),
            "turnaround": turnarounds.get(member.id),
            "companion_name": prof.companion_name,
            "companion_turnaround": companion_turnarounds.get(member.id),
            "episode_count": ep_counts.get(prof.name, 0),
        })

    newest_first = list(reversed(site_episodes))
    latest = newest_first[0] if newest_first else None
    has_eps = bool(site_episodes)
    latest_href = f"episodes/{html.escape(latest['episode_id'])}.html" if latest else "cast.html"
    hero_meta = (
        ui["hero_meta_count"].format(n=len(site_episodes), handle=loc.x_handle)
        if has_eps
        else ui["hero_meta_soon"].format(handle=loc.x_handle)
    )
    primary_cta_label = ui["cta_latest"] if has_eps else ui["cta_cast"]

    cast_tabs = [
        f'<button type="button" class="cast-tab is-active" data-cast="" aria-pressed="true">{html.escape(ui["tab_all"])}</button>'
    ]
    for c in cast_payload:
        cast_tabs.append(
            f'<button type="button" class="cast-tab" data-cast="{html.escape(c["name"])}" aria-pressed="false">'
            f'{html.escape(c["name"])}</button>'
        )

    if has_eps:
        cards_html = "".join(
            _locale_episode_card(loc, ep, root_to_loc="", include_filter_attrs=True)
            for ep in newest_first
        )
        archive_body = f"""
        <div class="section-bar">
          <div>
            <h2 class="section-h2">{html.escape(ui['archive_h2'])}</h2>
            <p class="section-sub" id="resultCountMeta">{html.escape(ui['archive_count'].format(v=len(site_episodes), t=len(site_episodes)))}</p>
          </div>
          <div class="archive-controls">
            <input type="search" id="searchInput" class="en-input" placeholder="{html.escape(ui['search_ph'])}" aria-label="{html.escape(ui['search_ph'])}" autocomplete="off">
            <select id="sortSelect" class="en-select" aria-label="Sort">
              <option value="newest">{html.escape(ui['sort_newest'])}</option>
              <option value="oldest">{html.escape(ui['sort_oldest'])}</option>
            </select>
          </div>
        </div>
        <div class="cast-tabs" id="castFilterBar" role="group" aria-label="{html.escape(ui['nav_cast'])}">
          {''.join(cast_tabs)}
        </div>
        <div class="strip-grid" id="episodeGrid">{cards_html}</div>
        <div id="emptyState" class="empty-state" hidden>
          <p>{html.escape(ui['empty_msg'])}</p>
          <button type="button" id="resetFiltersBtn" class="btn btn-secondary">{html.escape(ui['empty_reset'])}</button>
        </div>
        """
    else:
        archive_body = f"""
        <div class="section-bar">
          <div>
            <h2 class="section-h2">{html.escape(ui['archive_h2'])}</h2>
          </div>
        </div>
        <div class="coming-soon-panel">
          <h3>{html.escape(ui['coming_title'])}</h3>
          <p>{html.escape(ui['coming_body'])}</p>
          <div class="btn-row">
            <a class="btn btn-primary" href="../en/index.html">{html.escape(ui['cta_en_fallback'])}</a>
            <a class="btn btn-secondary" href="cast.html">{html.escape(ui['cta_cast'])}</a>
          </div>
        </div>
        """

    embedded_home = _safe_json({
        "episodes": [
            {"episode_id": e["episode_id"], "episode_number": e["episode_number"], "title": e["title"]}
            for e in site_episodes
        ],
        "rootPrefix": "",
        "currentEpisodeId": "",
        "readKey": f"slopwow_{loc.code}_read_v1",
        "i18n": {
            "countFmt": ui["archive_count"],
            "castFmt": ui["cast_filtered"],
            "copied": ui["copied"],
            "copiedToast": ui["copied_toast"],
        },
    })

    index_title = loc.site_name
    index_social = _locale_social_meta(
        loc,
        title=index_title,
        description=loc.site_description,
        og_type="website",
        path_from_site_root=f"{loc.route_dir}/",
        image_rel_from_site_root=og_rel_from_site,
        base_url=clean_base,
        root_to_site="../",
        page_kind="index",
    )

    index_html = f"""<!DOCTYPE html>
<html lang="{loc.html_lang}" data-type="product">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{html.escape(index_title)}</title>
{index_social}
{_locale_head_assets(loc, "../", en_css_qs, ads_head=ads_head)}
</head>
<body data-page="home">
  {_locale_nav(loc, active="home", root_to_loc="", root_to_site="../", has_episodes=has_eps)}

  <main id="main-content" class="en-main">
    <section class="en-hero" data-enter>
      <div class="wrap hero-split">
        <div class="hero-copy">
          <p class="hero-meta-line">{html.escape(hero_meta)}</p>
          <h1 class="hero-h1">{html.escape(loc.site_name)}</h1>
          <div class="btn-row">
            <a class="btn btn-primary" href="{latest_href}">{html.escape(primary_cta_label)}</a>
            <a class="btn btn-secondary" href="{html.escape(loc.x_profile_url)}" target="_blank" rel="noopener noreferrer">{html.escape(ui['cta_follow'].format(handle=loc.x_handle))}</a>
          </div>
        </div>
        <div class="hero-manga-spread">
          <a class="manga-panel manga-panel--tall" href="{latest_href}" aria-label="{html.escape(loc.site_name)}">
            <img src="{hero_dice_rel}" alt="Chibi Tauren Druid lifting golden loot dice" width="760" height="620" loading="eager" decoding="async" fetchpriority="high">
          </a>
          <a class="manga-panel manga-panel--wide" href="{latest_href}" aria-label="{html.escape(loc.site_name)}">
            <img src="{hero_pala_rel}" alt="Smiling Undead Paladin chibi portrait" width="900" height="500" loading="eager" decoding="async">
          </a>
          <a class="manga-panel manga-panel--bust manga-panel--mobile-hide" href="cast.html#skyborne_mage" aria-label="{html.escape(loc.cast['skyborne_mage'].name)}">
            <img src="{hero_mage_rel}" alt="Chibi Skyborne Mage behind water flasks" width="460" height="440" loading="eager" decoding="async">
          </a>
          <a class="manga-panel manga-panel--bust manga-panel--mobile-hide" href="cast.html#human_warlock" aria-label="{html.escape(loc.cast['human_warlock'].name)}">
            <img src="{hero_warlock_rel}" alt="Chibi Human Warlock and Voidwalker" width="460" height="440" loading="eager" decoding="async">
          </a>
        </div>
      </div>
    </section>

    <section class="en-section" id="strips" aria-label="{html.escape(ui['archive_h2'])}">
      <div class="wrap">
        {archive_body}
        {ad_archive_html}
      </div>
    </section>
  </main>

  {_locale_footer(loc, len(site_episodes), "", "../", page_kind="index")}

  <script>window.__SLOPWOW_EN__ = {embedded_home};</script>
  <script src="../en/assets/en_app.js{en_js_qs}"></script>
</body>
</html>
"""
    (loc_root / "index.html").write_text(index_html, encoding="utf-8")

    # Cast page (`site/<route>/cast.html`)
    cast_cards: list[str] = []
    for idx, c in enumerate(cast_payload, start=1):
        avatar_html = (
            f'<img src="../{html.escape(c["portrait"])}" alt="{html.escape(c["name"])}" class="cast-portrait" width="84" height="84" loading="lazy">'
            if c.get("portrait")
            else ""
        )
        turnaround_html = ""
        if c.get("turnaround"):
            t_src = f"../{html.escape(c['turnaround'])}"
            turnaround_html = (
                f'<button type="button" class="sheet-btn" data-lightbox-src="{t_src}" '
                f'aria-label="{html.escape(c["name"])}">'
                f'<img src="{t_src}" alt="{html.escape(c["name"])}" loading="lazy">'
                f"</button>"
            )
        comp_html = ""
        if c.get("companion_name") and c.get("companion_turnaround"):
            ct_src = f"../{html.escape(c['companion_turnaround'])}"
            cn = html.escape(c["companion_name"])
            comp_html = (
                f'<p class="cast-code">{cn}</p>'
                f'<button type="button" class="sheet-btn" data-lightbox-src="{ct_src}" '
                f'aria-label="{cn}">'
                f'<img src="{ct_src}" alt="{cn}" loading="lazy">'
                f"</button>"
            )
        ep_link_html = (
            f'<a class="text-link" href="index.html?cast={quote(c["name"], safe="")}">{html.escape(ui["view_strips"])}</a>'
            if has_eps
            else f'<a class="text-link" href="../en/index.html">{html.escape(ui["cta_en_fallback"])}</a>'
        )
        cast_cards.append(f"""
          <article class="cast-card" id="{html.escape(c['id'])}" data-faction="{html.escape(c['faction'])}">
            <div class="cast-top">
              {avatar_html}
              <div>
                <p class="cast-code">0{idx} · {html.escape(c['faction_label'])}</p>
                <h2 class="cast-name">{html.escape(c['name'])}</h2>
                <p class="cast-role">{html.escape(c['role_tag'])}</p>
              </div>
            </div>
            <p class="cast-bio">{html.escape(c['personality'])}</p>
            {turnaround_html}
            {comp_html}
            <div class="cast-foot">
              <span class="cast-count">{html.escape(ui['ep_count_unit'].format(n=c['episode_count']))}</span>
              {ep_link_html}
            </div>
          </article>
        """)

    cast_title = f"{ui['nav_cast']} | {loc.site_name}"
    cast_social = _locale_social_meta(
        loc,
        title=cast_title,
        description=ui["cast_lead"],
        og_type="website",
        path_from_site_root=f"{loc.route_dir}/cast.html",
        image_rel_from_site_root=og_rel_from_site,
        base_url=clean_base,
        root_to_site="../",
        page_kind="cast",
    )
    cast_html = f"""<!DOCTYPE html>
<html lang="{loc.html_lang}" data-type="product">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{html.escape(cast_title)}</title>
{cast_social}
{_locale_head_assets(loc, "../", en_css_qs, ads_head=ads_head)}
</head>
<body data-page="cast">
  {_locale_nav(loc, active="cast", root_to_loc="", root_to_site="../", has_episodes=has_eps)}

  <main id="main-content" class="en-main">
    <section class="cast-head" data-enter>
      <div class="wrap">
        <p class="hero-meta-line">{html.escape(ui['cast_meta'])}</p>
        <h1 class="hero-h1">{html.escape(ui['cast_h1'])}</h1>
        <p class="hero-lead">{html.escape(ui['cast_lead'])}</p>
      </div>
    </section>

    <section class="en-section" aria-label="{html.escape(ui['cast_h2'])}">
      <div class="wrap">
        <div class="section-bar">
          <div>
            <h2 class="section-h2">{html.escape(ui['cast_h2'])}</h2>
            <p class="section-sub" id="castCountMeta">{html.escape(ui['cast_count'].format(n=len(cast_payload)))}</p>
          </div>
          <div class="cast-tabs" id="castFactionFilter" role="group" aria-label="{html.escape(ui['cast_h2'])}" style="border:0;padding:0;margin:0;">
            <button type="button" class="cast-tab is-active" data-faction="" aria-pressed="true">{html.escape(ui['faction_all'])}</button>
            <button type="button" class="cast-tab" data-faction="Horde" aria-pressed="false">{html.escape(ui['faction_horde'])}</button>
            <button type="button" class="cast-tab" data-faction="Alliance" aria-pressed="false">{html.escape(ui['faction_alliance'])}</button>
            <button type="button" class="cast-tab" data-faction="Neutral-Skyborne" aria-pressed="false">{html.escape(ui['faction_skyborne'])}</button>
          </div>
        </div>
        <div class="cast-grid" id="castGrid">{''.join(cast_cards)}</div>
      </div>
    </section>
  </main>

  <div id="lightbox" class="lightbox" hidden aria-modal="true" role="dialog" aria-label="Turnaround">
    <button type="button" id="lightboxClose" class="lightbox-close" aria-label="Close">×</button>
    <div class="lightbox-inner"><img id="lightboxImg" alt="Turnaround preview"></div>
  </div>

  {_locale_footer(loc, len(site_episodes), "", "../", page_kind="cast")}

  <script>window.__SLOPWOW_EN__ = {embedded_home};</script>
  <script src="../en/assets/en_app.js{en_js_qs}"></script>
</body>
</html>
"""
    (loc_root / "cast.html").write_text(cast_html, encoding="utf-8")

    # Episode reader pages (`site/<route>/episodes/<id>.html`)
    valid_html = {f"{e['episode_id']}.html" for e in site_episodes}
    for stale_html in loc_ep_html.glob("*.html"):
        if stale_html.name not in valid_html:
            stale_html.unlink(missing_ok=True)

    for idx, ep in enumerate(site_episodes):
        prev_ep = site_episodes[idx - 1] if idx > 0 else None
        next_ep = site_episodes[idx + 1] if idx < len(site_episodes) - 1 else None
        siblings = story_key_map.get(ep.get("story_key", ""), {})
        recs = [e for j, e in enumerate(site_episodes) if j != idx]
        recs.reverse()
        recs = recs[:3]

        ep_title = f"EP.{ep['episode_number']:02d} {ep['title']} | {loc.site_name}"
        ep_path = f"{loc.route_dir}/episodes/{ep['episode_id']}.html"
        share_url = f"{clean_base}/{ep_path}" if clean_base else ep_path
        og_img = f"{loc.route_dir}/{ep['thumb_image'].split('?', 1)[0]}"
        tweet_text = f"EP.{ep['episode_number']:02d}: {ep['title']} via {loc.x_handle} {loc.x_hashtags}"
        x_intent = (
            "https://twitter.com/intent/tweet?text="
            + quote(tweet_text, safe="")
            + "&url="
            + quote(share_url, safe="")
        )

        ep_social = _locale_social_meta(
            loc,
            title=ep_title,
            description=ep["subtitle"],
            og_type="article",
            path_from_site_root=ep_path,
            image_rel_from_site_root=og_img or og_rel_from_site,
            base_url=clean_base,
            root_to_site="../../",
            page_kind="episode",
            sibling_episode_urls=siblings,
        )

        cast_links = "".join(
            f'<a href="../cast.html#{html.escape(ch["id"])}">{html.escape(ch["name"])}</a>'
            for ch in ep["cast_chips"]
        )
        pages_html = "".join(
            f'<figure class="reader-page-item">'
            f'<img src="../{html.escape(p_rel)}" alt="EP.{ep["episode_number"]:02d} Page {p_i}" class="reader-page-img" loading="lazy" decoding="async"></figure>'
            for p_i, p_rel in enumerate(ep["page_images"], start=1)
        )
        jump_opts = "".join(
            f'<option value="{html.escape(e["episode_id"])}"'
            f'{" selected" if e["episode_id"] == ep["episode_id"] else ""}>'
            f'EP.{e["episode_number"]:02d} {html.escape(e["title"])}</option>'
            for e in reversed(site_episodes)
        )

        def _pager(target: dict[str, Any] | None, is_next: bool) -> str:
            if not target:
                if is_next:
                    return f'<div class="pager-card pager-next is-disabled"><div><span class="pager-dir">{html.escape(ui["next_strip"])}</span><span class="pager-title">{html.escape(ui["latest_reached"])}</span></div></div>'
                return f'<div class="pager-card is-disabled"><div><span class="pager-dir">{html.escape(ui["prev_strip"])}</span><span class="pager-title">{html.escape(ui["ep01_label"])}</span></div></div>'
            href = f"../episodes/{html.escape(target['episode_id'])}.html"
            th = f'<img src="../{html.escape(target["thumb_image"])}" alt="EP.{target["episode_number"]:02d}" class="pager-thumb" width="88" height="66" loading="lazy">'
            if is_next:
                return f'<a class="pager-card pager-next" href="{href}"><div><span class="pager-dir">{html.escape(ui["next_strip"])}</span><span class="pager-title">EP.{target["episode_number"]:02d} {html.escape(target["title"])}</span></div>{th}</a>'
            return f'<a class="pager-card" href="{href}">{th}<div><span class="pager-dir">{html.escape(ui["prev_strip"])}</span><span class="pager-title">EP.{target["episode_number"]:02d} {html.escape(target["title"])}</span></div></a>'

        rec_html = "".join(
            _locale_episode_card(loc, r, root_to_loc="../", include_filter_attrs=False)
            for r in recs
        )
        rec_block = (
            f'<section class="en-section" style="padding:48px 0 0;border-bottom:0;" aria-label="{html.escape(ui["more_strips"])}">'
            f'<div class="section-bar"><h2 class="section-h2">{html.escape(ui["more_strips"])}</h2></div>'
            f'<div class="strip-grid">{rec_html}</div></section>'
            if recs
            else ""
        )

        embedded_ep = _safe_json({
            "episodes": [
                {"episode_id": e["episode_id"], "episode_number": e["episode_number"], "title": e["title"]}
                for e in site_episodes
            ],
            "rootPrefix": "../",
            "currentEpisodeId": ep["episode_id"],
            "readKey": f"slopwow_{loc.code}_read_v1",
            "i18n": {
                "countFmt": ui["archive_count"],
                "castFmt": ui["cast_filtered"],
                "copied": ui["copied"],
                "copiedToast": ui["copied_toast"],
            },
        })

        ep_html = f"""<!DOCTYPE html>
<html lang="{loc.html_lang}" data-type="product">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{html.escape(ep_title)}</title>
{ep_social}
{_locale_head_assets(loc, "../../", en_css_qs, ads_head=ads_head)}
</head>
<body data-page="episode">
  <div class="read-progress" aria-hidden="true"><div class="read-progress-bar" id="readProgressBar"></div></div>
  {_locale_nav(loc, active="episode", root_to_loc="../", root_to_site="../../", has_episodes=True, sibling_episode_urls=siblings)}

  <main id="main-content" class="en-main">
    <div class="reader-wrap">
      <div class="reader-bar">
        <a class="text-link" href="../index.html">{html.escape(ui['all_strips'])}</a>
        <div class="reader-tools">
          <div class="seg-toggle" role="group" aria-label="View mode">
            <button type="button" class="mode-btn is-active" data-mode="full" aria-pressed="true">{html.escape(ui['mode_full'])}</button>
            <button type="button" class="mode-btn" data-mode="pages" aria-pressed="false">{html.escape(ui['mode_pages'])}</button>
          </div>
          <select id="epJumpSelect" class="en-select" aria-label="Jump">{jump_opts}</select>
          <button type="button" class="btn btn-secondary js-share-url" data-share-url="{html.escape(share_url)}">{html.escape(ui['copy_link'])}</button>
        </div>
      </div>

      <header class="reader-head" data-enter>
        <p class="reader-kicker">EP.{ep['episode_number']:02d} · {html.escape(ep['date_short'])} · {ep['cut_count']} {html.escape(ui['panels_unit'])}</p>
        <h1 class="reader-h1">{html.escape(ep['title'])}</h1>
        <p class="reader-lead">{html.escape(ep['subtitle'])}</p>
        <div class="reader-head-row">
          <div class="cast-inline-links">{cast_links}</div>
          <a class="btn btn-secondary" href="{html.escape(x_intent)}" target="_blank" rel="noopener noreferrer">{html.escape(ui['share_x'])}</a>
        </div>
      </header>

      <section class="comic-stage" aria-label="Comic strip">
        <div id="readerFullView">
          <img src="../{html.escape(ep['full_image'])}" alt="EP.{ep['episode_number']:02d} {html.escape(ep['title'])}" class="reader-full-img" width="900" loading="eager" decoding="async" fetchpriority="high">
        </div>
        <div id="readerPagesView" class="reader-pages-view" hidden>{pages_html}</div>
      </section>

      <section class="reader-action-bar" aria-label="Share">
        <p class="reader-action-copy">{html.escape(ui['action_follow'].format(handle=loc.x_handle))}</p>
        <div class="btn-row">
          <a class="btn btn-primary" href="{html.escape(x_intent)}" target="_blank" rel="noopener noreferrer">{html.escape(ui['share_x'])}</a>
          <button type="button" id="shareCopyBtn" class="btn btn-secondary js-share-url" data-share-url="{html.escape(share_url)}">{html.escape(ui['copy_link'])}</button>
          <button type="button" id="bottomRandomBtn" class="btn btn-secondary js-random-ep">{html.escape(ui['random_strip'])}</button>
        </div>
      </section>

      {render_episode_notes_html(loc.code, title=ep["title"], subtitle=ep["subtitle"], cast_names=ep["cast_used"], cut_count=ep["cut_count"])}
      {ad_reader_html}

      <nav class="pager-grid" aria-label="Episode navigation">
        {_pager(prev_ep, False)}
        {_pager(next_ep, True)}
      </nav>
      {rec_block}
    </div>
  </main>

  {_locale_footer(loc, len(site_episodes), "../", "../../", page_kind="episode", sibling_episode_urls=siblings)}

  <script>window.__SLOPWOW_EN__ = {embedded_ep};</script>
  <script src="../../en/assets/en_app.js{en_js_qs}"></script>
</body>
</html>
"""
        (loc_ep_html / f"{ep['episode_id']}.html").write_text(ep_html, encoding="utf-8")

    for pkind in ("about", "privacy"):
        p_title = p_copy["about_title"] if pkind == "about" else p_copy["privacy_title"]
        p_desc = p_copy["about_lead"] if pkind == "about" else p_copy["privacy_lead"]
        p_meta = _locale_social_meta(
            loc,
            title=f"{p_title} | {loc.site_name}",
            description=p_desc,
            og_type="website",
            path_from_site_root=f"{loc.route_dir}/{pkind}.html",
            image_rel_from_site_root=og_rel_from_site,
            base_url=clean_base,
            root_to_site="../",
            page_kind=pkind,
        )
        (loc_root / f"{pkind}.html").write_text(
            render_policy_page_html(
                page_kind=pkind,
                html_lang=loc.html_lang,
                locale_code=loc.code,
                site_name=loc.site_name,
                head_meta_html=p_meta,
                head_assets_html=_locale_head_assets(loc, "../", en_css_qs, ads_head=ads_head),
                nav_html=_locale_nav(loc, active=pkind, root_to_loc="", root_to_site="../", has_episodes=has_eps),
                footer_html=_locale_footer(loc, len(site_episodes), "", "../", page_kind=pkind),
                en_js_src=f"../en/assets/en_app.js{en_js_qs}",
                embedded_json=embedded_home,
            ),
            encoding="utf-8",
        )

    st_ui = STICKERS_UI.get(loc.code, STICKERS_UI["en"])
    st_meta = _locale_social_meta(
        loc,
        title=f"{st_ui['title']} | {loc.site_name}",
        description=st_ui["meta_desc"],
        og_type="website",
        path_from_site_root=f"{loc.route_dir}/stickers.html",
        image_rel_from_site_root=og_rel_from_site,
        base_url=clean_base,
        root_to_site="../",
        page_kind="stickers",
    )
    (loc_root / "stickers.html").write_text(
        render_stickers_page_html(
            locale_code=loc.code,
            html_lang=loc.html_lang,
            site_name=loc.site_name,
            ep_prefix=loc.ep_prefix,
            available_episode_numbers={int(e["episode_number"]) for e in site_episodes},
            pack_data=reaction_pack_data or {},
            head_meta_html=st_meta,
            head_assets_html=_locale_head_assets(loc, "../", en_css_qs, ads_head=ads_head),
            nav_html=_locale_nav(loc, active="stickers", root_to_loc="", root_to_site="../", has_episodes=has_eps),
            footer_html=_locale_footer(loc, len(site_episodes), "", "../", page_kind="stickers"),
            en_js_src=f"../en/assets/en_app.js{en_js_qs}",
            embedded_json=embedded_home,
            ad_slot_html=ad_archive_html,
        ),
        encoding="utf-8",
    )

    return [
        f"{canonical_base}/{loc.route_dir}/",
        f"{canonical_base}/{loc.route_dir}/stickers.html",
        f"{canonical_base}/{loc.route_dir}/cast.html",
        f"{canonical_base}/{loc.route_dir}/about.html",
        f"{canonical_base}/{loc.route_dir}/privacy.html",
        *(f"{canonical_base}/{loc.route_dir}/episodes/{e['episode_id']}.html" for e in site_episodes),
    ]


def build_all_secondary_locale_sites(
    data_root: Path,
    site_dir: Path,
    *,
    portraits: Mapping[str, str],
    turnarounds: Mapping[str, str],
    companion_turnarounds: Mapping[str, str],
    archive_base_url: str = DEFAULT_ARCHIVE_BASE_URL,
    reaction_packs: Mapping[str, Any] | None = None,
) -> list[str]:
    """Build `/de/`, `/fr/`, `/es/`, `/zh/`, and `/ko/` static web archives and return all sitemap URLs."""
    story_key_map = build_story_key_map(data_root)
    packs_by_locale = (reaction_packs or {}).get("locales", {}) if isinstance(reaction_packs, Mapping) else {}
    urls: list[str] = []
    for code in ("de", "fr", "es", "zh", "ko"):
        urls.extend(
            build_single_locale_site(
                code,
                data_root,
                site_dir,
                portraits=portraits,
                turnarounds=turnarounds,
                companion_turnarounds=companion_turnarounds,
                story_key_map=story_key_map,
                archive_base_url=archive_base_url,
                reaction_pack_data=packs_by_locale.get(code),
            )
        )
    return urls


# ---------------------------------------------------------------------------
# Per-Country X (Twitter) Account Branding & 4-Card Swipe Kit Generator
# ---------------------------------------------------------------------------

def generate_locale_x_branding(
    locale_code: str,
    assets_dir: Path,
    out_dir: Path,
) -> tuple[Path, Path]:
    """Generate localized X header banner (`1500x500`) and OG card (`1200x630`) for a target country."""
    from wow_sloptoon.x_branding import (
        EDITORIAL_BLUE,
        EDITORIAL_INK,
        EDITORIAL_MUTED,
        _draw_tracked_text,
        _load_editorial_font,
        _place_cut_in_panel,
    )
    from wow_sloptoon.composer import load_font

    loc = GLOBAL_LOCALES[locale_code]
    out_dir.mkdir(parents=True, exist_ok=True)
    x_src = assets_dir / "x_branding"
    p_dice = x_src / "showcase_dice.jpg" if (x_src / "showcase_dice.jpg").exists() else assets_dir / "style_master_ep025.jpg"
    p_pala = x_src / "showcase_paladin.jpg" if (x_src / "showcase_paladin.jpg").exists() else assets_dir / "style_master_ep077.jpg"
    p_mage = x_src / "showcase_mage.png"
    p_lock = x_src / "showcase_warlock.png"

    use_cjk = loc.html_lang == "ko" or loc.html_lang.startswith("zh")
    f_mono_sm = _load_editorial_font(15, style="mono")
    f_wordmark = _load_editorial_font(62, style="black")
    f_sub = load_font(20, weight="Medium", lang=loc.code) if use_cjk else _load_editorial_font(20, style="regular")
    f_meta_b = _load_editorial_font(18, style="bold")
    f_meta_url = _load_editorial_font(17, style="mono")

    # 1. X Header Banner (1500 x 500)
    hdr = Image.new("RGB", (1500, 500), PURE_WHITE)
    d = ImageDraw.Draw(hdr)
    lx = 56
    d.text((lx, 56), loc.header_kicker, font=f_mono_sm, fill=EDITORIAL_MUTED)
    _draw_tracked_text(d, (lx - 2, 88), loc.site_name, f_wordmark, EDITORIAL_INK, tracking=-2.2)
    d.line([(lx, 178), (lx + 72, 178)], fill=EDITORIAL_INK, width=3)
    d.text((lx, 200), loc.header_line1, font=f_sub, fill=EDITORIAL_INK)
    d.text((lx, 234), loc.header_line2, font=f_sub, fill=EDITORIAL_MUTED)

    meta_x = 326
    d.line([(meta_x, 366), (536, 366)], fill=(224, 224, 220), width=1)
    d.text((meta_x, 382), loc.x_handle, font=f_meta_b, fill=EDITORIAL_INK)
    d.text((meta_x, 414), f"slopwow.github.io/{loc.route_dir}", font=f_meta_url, fill=EDITORIAL_BLUE)

    gap = 14
    _place_cut_in_panel(hdr, (564, 26, 1020, 474), p_dice, mode="contain", pad_px=14, border_px=3.0)
    _place_cut_in_panel(hdr, (1020 + gap, 26, 1474, 250), p_pala, mode="cover_bust", bottom_anchor=True, border_px=3.0)
    sub_x0 = 1020 + gap
    sub_w = (1474 - sub_x0 - gap) // 2
    if p_mage.exists():
        _place_cut_in_panel(hdr, (sub_x0, 250 + gap, sub_x0 + sub_w, 474), p_mage, mode="cover_fill", pad_px=6, bottom_anchor=True, border_px=3.0)
    if p_lock.exists():
        _place_cut_in_panel(hdr, (sub_x0 + sub_w + gap, 250 + gap, 1474, 474), p_lock, mode="cover_fill", pad_px=6, bottom_anchor=True, border_px=3.0)

    header_path = out_dir / "header_banner_1500x500.png"
    hdr.save(header_path, format="PNG", optimize=True)

    # 2. OG Card (1200 x 630)
    og = Image.new("RGB", (1200, 630), PURE_WHITE)
    od = ImageDraw.Draw(og)
    olx = 56
    od.text((olx, 82), loc.header_kicker, font=f_mono_sm, fill=EDITORIAL_MUTED)
    _draw_tracked_text(od, (olx - 2, 118), loc.site_name, f_wordmark, EDITORIAL_INK, tracking=-2.2)
    od.line([(olx, 210), (olx + 72, 210)], fill=EDITORIAL_INK, width=3)
    od.text((olx, 238), loc.header_line1, font=f_sub, fill=EDITORIAL_INK)
    od.text((olx, 274), loc.header_line2, font=f_sub, fill=EDITORIAL_MUTED)
    od.line([(olx, 494), (508, 494)], fill=(224, 224, 220), width=1)
    od.text((olx, 514), loc.x_handle, font=_load_editorial_font(20, style="bold"), fill=EDITORIAL_INK)
    od.text((olx, 548), f"slopwow.github.io/{loc.route_dir}", font=_load_editorial_font(19, style="mono"), fill=EDITORIAL_BLUE)

    _place_cut_in_panel(og, (552, 36, 1164, 308), p_pala, mode="cover_bust", bottom_anchor=True, border_px=3.0)
    _place_cut_in_panel(og, (552, 324, 1164, 594), p_dice, mode="contain", pad_px=14, border_px=3.0)

    og_path = out_dir / "og_card_1200x630.png"
    og.save(og_path, format="PNG", optimize=True)
    return header_path, og_path


def build_locale_x_launch_kit(
    locale_code: str,
    *,
    project_root: Path,
) -> Path:
    """Export per-country X account setup guide, branding banners, and 4-card swipe packs."""
    from wow_sloptoon.x_branding import (
        EDITORIAL_BLUE,
        EDITORIAL_INK,
        EDITORIAL_MUTED,
        _draw_tracked_text,
        _load_editorial_font,
        _place_cut_in_panel,
    )
    from wow_sloptoon.composer import load_font

    loc = GLOBAL_LOCALES[locale_code]
    assets_dir = project_root / "assets"
    branding_out = assets_dir / "x_branding" / loc.code
    generate_locale_x_branding(locale_code, assets_dir, branding_out)

    x_dir = project_root / "data" / "x_kit" / loc.code
    x_dir.mkdir(parents=True, exist_ok=True)
    posts_root = x_dir / "posts"
    if posts_root.exists():
        shutil.rmtree(posts_root)
    posts_root.mkdir(parents=True, exist_ok=True)

    ep_json = project_root / "data" / loc.data_dir_name / "episodes.json"
    records = load_global_episodes(ep_json) if ep_json.exists() else []
    ordered_desc = sorted(records, key=lambda r: r.episode_number, reverse=True)
    use_cjk = loc.html_lang == "ko" or loc.html_lang.startswith("zh")

    guide = [
        f"# {loc.site_name} ({loc.iso_short}) Localized Share Pack — Single Account `{loc.x_handle}`",
        "",
        f"> Official X account is unified on English **`{loc.x_handle}`** (`https://slopwow.github.io/en/`). "
        "Do NOT overwrite the account bio/website with localized values; use these packs for localized quote/reply shares.",
        "",
        "## 1. Localized Assets",
        "",
        "| Asset | Path |",
        "| :--- | :--- |",
        f"| **Archive URL** | `https://slopwow.github.io/{loc.route_dir}/` |",
        f"| **OG / Share Card (1200x630)** | `assets/x_branding/{loc.code}/og_card_1200x630.png` |",
        f"| **Header Reference (1500x500)** | `assets/x_branding/{loc.code}/header_banner_1500x500.png` |",
        "",
        f"## 2. Ready-to-Share Episode Packs ({len(ordered_desc)} strips)",
        "",
    ]

    for ep in ordered_desc:
        pack_dir = posts_root / ep.episode_id
        pack_dir.mkdir(parents=True, exist_ok=True)
        for idx, p_rel in enumerate(ep.page_images_rel[:3], start=1):
            src = project_root / p_rel
            if src.exists():
                shutil.copy2(src, pack_dir / f"{idx}_page_{idx}{src.suffix.lower()}")

        # Render localized 4th swipe CTA card (900x1320)
        cta_card = Image.new("RGB", (900, 1320), PURE_WHITE)
        d = ImageDraw.Draw(cta_card)
        cx = 450.0
        draw_4x_rect_border(cta_card, (36, 36, 864, 1284), stroke_px=3.0, color=EDITORIAL_INK)
        f_mono = _load_editorial_font(18, style="mono")
        f_logo = _load_editorial_font(66, style="black")
        f_sub = load_font(22, weight="Medium", lang=loc.code) if use_cjk else _load_editorial_font(22, style="regular")
        f_cta = load_font(24, weight="Bold", lang=loc.code) if use_cjk else _load_editorial_font(25, style="bold")
        f_url = _load_editorial_font(23, style="mono")

        kicker = f"EP.{ep.episode_number:02d}  /  {loc.iso_short}"
        d.text((round(cx - float(d.textlength(kicker, font=f_mono)) / 2), 96), kicker, font=f_mono, fill=EDITORIAL_MUTED)
        panel_art = assets_dir / ("style_master_ep077.jpg" if ep.episode_number % 2 == 1 else "style_master_ep025.jpg")
        _place_cut_in_panel(
            cta_card,
            (96, 168, 804, 628),
            panel_art,
            mode="cover_bust" if ep.episode_number % 2 == 1 else "contain",
            pad_px=20,
            bottom_anchor=(ep.episode_number % 2 == 1),
            border_px=3.0,
        )
        lw = sum(float(d.textlength(ch, font=f_logo)) for ch in loc.site_name) - 2.2 * (len(loc.site_name) - 1)
        _draw_tracked_text(d, (cx - lw / 2, 704), loc.site_name, f_logo, EDITORIAL_INK, tracking=-2.2)

        d.line([(cx - 48, 804), (cx + 48, 804)], fill=EDITORIAL_INK, width=3)
        sub_txt = loc.ui.get("cta_card_sub", loc.site_tagline)
        d.text((round(cx - float(d.textlength(sub_txt, font=f_sub)) / 2), 838), sub_txt, font=f_sub, fill=EDITORIAL_MUTED)

        d.rounded_rectangle([166, 938, 734, 1020], radius=4, fill=EDITORIAL_INK)
        cta_txt = loc.ui.get("cta_card_follow", f"Follow {loc.x_handle} on X").format(handle=loc.x_handle)
        cw = float(d.textlength(cta_txt, font=f_cta))
        cbb = d.textbbox((0, 0), cta_txt, font=f_cta)
        d.text((round(cx - cw / 2), round(979 - (cbb[3] - cbb[1]) / 2 - cbb[1])), cta_txt, font=f_cta, fill=PURE_WHITE)

        d.rounded_rectangle([166, 1048, 734, 1126], radius=4, fill=PURE_WHITE, outline=EDITORIAL_INK, width=2)
        url_txt = f"slopwow.github.io/{loc.route_dir}"
        uw = float(d.textlength(url_txt, font=f_url))
        ubb = d.textbbox((0, 0), url_txt, font=f_url)
        d.text((round(cx - uw / 2), round(1087 - (ubb[3] - ubb[1]) / 2 - ubb[1])), url_txt, font=f_url, fill=EDITORIAL_BLUE)

        foot = loc.ui.get("cta_card_foot", "Read free in your browser.")
        d.text((round(cx - float(d.textlength(foot, font=f_sub)) / 2), 1182), foot, font=f_sub, fill=EDITORIAL_MUTED)
        cta_card.save(pack_dir / "4_follow_cta.png", format="PNG", optimize=True)

        ep_url = f"https://slopwow.github.io/{loc.route_dir}/episodes/{ep.episode_id}.html"
        guide.extend([
            f"### EP.{ep.episode_number:02d} — {ep.title} (`data/x_kit/{loc.code}/posts/{ep.episode_id}/`)",
            "```text",
            ep.x_hook or f"EP.{ep.episode_number}: {ep.title}",
            "",
            ep_url,
            loc.x_hashtags,
            "```",
            "",
        ])

    guide_path = x_dir / "X_SETUP_AND_POSTS.md"
    guide_path.write_text("\n".join(guide), encoding="utf-8")
    return guide_path


def build_all_locale_x_kits(project_root: Path) -> dict[str, Path]:
    """Generate the primary English `@slopwowtoon` X launch kit plus localized share packs for all 6 locales."""
    from wow_sloptoon.en_edition import load_en_episodes
    from wow_sloptoon.x_branding import build_x_launch_kit

    root = Path(project_root)
    out: dict[str, Path] = {}
    en_json = root / "data" / "en" / "episodes.json"
    if en_json.exists():
        en_records = load_en_episodes(en_json)
        out["en"] = build_x_launch_kit(
            en_records,
            project_root=root,
            branding_dir=root / "assets" / "x_branding",
            x_kit_dir=root / "data" / "x_kit",
        )
    for code in ("de", "fr", "es", "zh", "ko"):
        out[code] = build_locale_x_launch_kit(code, project_root=root)
    return out
