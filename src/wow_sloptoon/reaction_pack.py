"""DCCon-style 6-language Reaction Sticker Pack generator & HTML renderer for SlopWowToon.

Extracts 20 curated, wordless high-expression chibi SD cuts from the existing archive
(0 extra image generation cost) and renders crisp 512x512 PNG reaction stickers:
- 6 localized captioned editions (`en`, `de`, `fr`, `es`, `zh`, `ko`) with bold
  double-outlined comic typography tailored for Discord, X reply memes, and guild chat
- 1 shared textless `clean` edition (ideal for tiny Discord custom emojis)
- Zero watermarks — crisp, ad-free chibi reaction art ready for guild Discords & textless X replies
- Ready-to-upload `.zip` packs + localized `stickers.html` pages with 1-click Copy Image
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from PIL import Image, ImageDraw, ImageFont

from wow_sloptoon.composer import (
    BOT_BOX_RECT,
    INK_BLACK,
    PURE_WHITE,
    clean_white_bg,
    extract_art_bbox,
    load_font,
)

STICKER_SIZE: int = 512
STICKER_SUPERSAMPLE: int = 2
STICKER_WATERMARK_TEXT: str = ""
STICKER_LOCALE_ORDER: tuple[str, ...] = ("en", "de", "fr", "es", "zh", "ko")


@dataclass(frozen=True)
class StickerSpec:
    """Metadata and 6-language localized captions for one curated reaction sticker."""

    order: int
    id: str
    episode_number: int
    cast_id: str
    sources: tuple[str, ...]
    accent_rgb: tuple[int, int, int]
    captions: Mapping[str, str]
    tags: tuple[str, ...] = ()


CURATED_STICKERS: tuple[StickerSpec, ...] = (
    StickerSpec(
        order=1,
        id="oom",
        episode_number=10,
        cast_id="skyborne_mage",
        sources=(
            "assets/x_branding/showcase_mage.png",
            "episode_bot:en010:page_2.jpg",
        ),
        accent_rgb=(14, 165, 233),
        captions={
            "en": "OOM",
            "de": "KEIN MANA",
            "fr": "OOM !!",
            "es": "SIN MANÁ",
            "zh": "沒魔了...",
            "ko": "마나 오링",
        },
        tags=("oom", "mana", "mage", "water"),
    ),
    StickerSpec(
        order=2,
        id="wipe",
        episode_number=18,
        cast_id="orc_warrior",
        sources=("episode_bot:en018:page_2.jpg",),
        accent_rgb=(239, 68, 68),
        captions={
            "en": "WIPE!!",
            "de": "WIPE!!",
            "fr": "WIPE !!",
            "es": "¡WIPE!",
            "zh": "滅團啦!!",
            "ko": "전멸각;;",
        },
        tags=("wipe", "panic", "tank", "run"),
    ),
    StickerSpec(
        order=3,
        id="no_heals",
        episode_number=17,
        cast_id="nightelf_priest",
        sources=("episode_bot:en017:page_2.jpg",),
        accent_rgb=(147, 51, 234),
        captions={
            "en": "NO HEALS :)",
            "de": "KEIN HEAL :)",
            "fr": "PAS DE HEAL :)",
            "es": "SIN HEAL :)",
            "zh": "放生你喔 :)",
            "ko": "힐 안 줌 :)",
        },
        tags=("healer", "priest", "smile", "toxic"),
    ),
    StickerSpec(
        order=4,
        id="all_good",
        episode_number=12,
        cast_id="undead_paladin",
        sources=(
            "assets/style_master_ep077.jpg",
            "assets/x_branding/showcase_paladin.jpg",
            "episode_bot:en012:page_2.jpg",
        ),
        accent_rgb=(245, 158, 11),
        captions={
            "en": "ALL GOOD :)",
            "de": "PASST SCHON :)",
            "fr": "TOUT VA BIEN :)",
            "es": "TODO BIEN :)",
            "zh": "沒事啦 :)",
            "ko": "괜찮음 :)",
        },
        tags=("ok", "chill", "paladin", "tank"),
    ),
    StickerSpec(
        order=5,
        id="kicked",
        episode_number=1,
        cast_id="human_warlock",
        sources=("episode_bot:en001:page_2.jpg",),
        accent_rgb=(124, 58, 237),
        captions={
            "en": "KICKED...",
            "de": "GEKICKT...",
            "fr": "KICK...",
            "es": "EXPULSADO...",
            "zh": "被踢了...",
            "ko": "파추당함...",
        },
        tags=("warlock", "summon", "kicked", "sad"),
    ),
    StickerSpec(
        order=6,
        id="need_100",
        episode_number=7,
        cast_id="tauren_druid",
        sources=(
            "assets/style_master_ep025.jpg",
            "assets/x_branding/showcase_dice.jpg",
        ),
        accent_rgb=(22, 163, 74),
        captions={
            "en": "NEED 100!",
            "de": "BEDARF 100!",
            "fr": "BESOIN 100 !",
            "es": "¡NECESIDAD!",
            "zh": "需求 100!",
            "ko": "주특입 100!",
        },
        tags=("need", "roll", "loot", "dice"),
    ),
    StickerSpec(
        order=7,
        id="who_pulled",
        episode_number=11,
        cast_id="human_warlock",
        sources=(
            "assets/x_branding/showcase_warlock.png",
            "episode_bot:en011:page_2.jpg",
        ),
        accent_rgb=(99, 102, 241),
        captions={
            "en": "WHO PULLED?",
            "de": "WER HAT GEPULLT?",
            "fr": "QUI A PULL ?",
            "es": "¿QUIÉN PULLEÓ?",
            "zh": "誰引到怪?!",
            "ko": "누가 애드냄?",
        },
        tags=("pull", "aggro", "sweat", "warlock"),
    ),
    StickerSpec(
        order=8,
        id="excuse_me",
        episode_number=16,
        cast_id="nightelf_priest",
        sources=(
            "data/raw_cuts/en016/cut_04.png",
            "episode_bot:en016:page_2.jpg",
        ),
        accent_rgb=(126, 34, 206),
        captions={
            "en": "EXCUSE ME?",
            "de": "BITTE WAS?",
            "fr": "PARDON ?",
            "es": "¿PERDÓN?",
            "zh": "你再說一次?",
            "ko": "방금 뭐라고?",
        },
        tags=("angry", "priest", "ninja", "loot"),
    ),
    StickerSpec(
        order=9,
        id="no_water",
        episode_number=22,
        cast_id="skyborne_mage",
        sources=("episode_bot:en022:page_2.jpg",),
        accent_rgb=(239, 68, 68),
        captions={
            "en": "NO WATER!",
            "de": "KEIN WASSER!",
            "fr": "PAS D'EAU !",
            "es": "¡SIN AGUA!",
            "zh": "沒水啦!!",
            "ko": "물빵 없어!!",
        },
        tags=("mage", "water", "triggered", "mad"),
    ),
    StickerSpec(
        order=10,
        id="healer_oom",
        episode_number=14,
        cast_id="nightelf_priest",
        sources=(
            "data/raw_cuts/en014/cut_04.png",
            "episode_bot:en014:page_2.jpg",
        ),
        accent_rgb=(59, 130, 246),
        captions={
            "en": "HEALER OOM",
            "de": "HEILER OOM",
            "fr": "HEAL OOM",
            "es": "HEAL SIN MANÁ",
            "zh": "補師沒魔了",
            "ko": "힐러 오링",
        },
        tags=("healer", "oom", "mana", "despair"),
    ),
    StickerSpec(
        order=11,
        id="skill_issue",
        episode_number=15,
        cast_id="gnome_rogue",
        sources=(
            "data/raw_cuts/en015/cut_04.png",
            "episode_bot:en015:page_2.jpg",
        ),
        accent_rgb=(236, 72, 153),
        captions={
            "en": "SKILL ISSUE",
            "de": "SKILL-ISSUE",
            "fr": "SKILL ISSUE",
            "es": "MANCO...",
            "zh": "技術問題",
            "ko": "손가락 이슈",
        },
        tags=("rogue", "pvp", "dizzy", "ko"),
    ),
    StickerSpec(
        order=12,
        id="hunter_loot",
        episode_number=23,
        cast_id="dwarf_hunter",
        sources=("episode_bot:en023:page_2.jpg",),
        accent_rgb=(21, 128, 61),
        captions={
            "en": "HUNTER LOOT",
            "de": "JÄGER-ITEM",
            "fr": "LOOT CHASSEUR",
            "es": "ARMA DE CAZA",
            "zh": "獵人武器",
            "ko": "냥꾼 무기임",
        },
        tags=("hunter", "bear", "loot", "clueless"),
    ),
    StickerSpec(
        order=13,
        id="pull_now",
        episode_number=20,
        cast_id="orc_warrior",
        sources=("episode_bot:en020:page_2.jpg",),
        accent_rgb=(234, 88, 12),
        captions={
            "en": "PULL NOW!",
            "de": "JETZT PULL!",
            "fr": "ON PULL !",
            "es": "¡A PULLEAR!",
            "zh": "開怪啦!!",
            "ko": "돌진 간다!!",
        },
        tags=("warrior", "charge", "hype", "pull"),
    ),
    StickerSpec(
        order=14,
        id="seriously",
        episode_number=21,
        cast_id="undead_paladin",
        sources=("episode_bot:en021:page_2.jpg",),
        accent_rgb=(51, 65, 85),
        captions={
            "en": "SERIOUSLY?",
            "de": "DEIN ERNST?",
            "fr": "SÉRIEUX ?",
            "es": "¿EN SERIO?",
            "zh": "認真的嗎...",
            "ko": "진심임...?",
        },
        tags=("deadpan", "paladin", "bruh", "stare"),
    ),
    StickerSpec(
        order=15,
        id="wait_what",
        episode_number=25,
        cast_id="orc_warrior",
        sources=("episode_bot:en025:page_2.jpg",),
        accent_rgb=(220, 38, 38),
        captions={
            "en": "WAIT WHAT?!",
            "de": "MOMENT MAL?!",
            "fr": "QUOI ?!",
            "es": "¿QUÉ?!",
            "zh": "等等啥情況?!",
            "ko": "잠만 뭐임?!",
        },
        tags=("shock", "wtf", "warrior", "confused"),
    ),
    StickerSpec(
        order=16,
        id="stop_pulling",
        episode_number=26,
        cast_id="orc_warrior",
        sources=("episode_bot:en026:page_2.jpg",),
        accent_rgb=(225, 29, 72),
        captions={
            "en": "STOP PULLING!",
            "de": "NICHT PULLEN!",
            "fr": "STOP PULL !",
            "es": "¡NO PULLEES!",
            "zh": "別再亂引了!",
            "ko": "선풀 좀 그만!",
        },
        tags=("tank", "angry", "pull", "warrior"),
    ),
    StickerSpec(
        order=17,
        id="bis_drop",
        episode_number=8,
        cast_id="skyborne_mage",
        sources=("episode_bot:en008:page_2.jpg",),
        accent_rgb=(2, 132, 199),
        captions={
            "en": "BiS DROP!!",
            "de": "BiS-LOOT!!",
            "fr": "LOOT BiS !!",
            "es": "¡CAYÓ BiS!",
            "zh": "畢業裝!!",
            "ko": "졸업템 떴다!!",
        },
        tags=("bis", "loot", "sparkle", "happy"),
    ),
    StickerSpec(
        order=18,
        id="gg_tysm",
        episode_number=24,
        cast_id="nightelf_priest",
        sources=("episode_bot:en024:page_2.jpg",),
        accent_rgb=(16, 185, 129),
        captions={
            "en": "GG! TYSM!",
            "de": "GG! DANKE!",
            "fr": "GG ! MERCI !",
            "es": "¡GG! ¡GRACIAS!",
            "zh": "GG 感謝團!",
            "ko": "수고하셨음!",
        },
        tags=("gg", "thanks", "wholesome", "priest"),
    ),
    StickerSpec(
        order=19,
        id="aggro",
        episode_number=5,
        cast_id="skyborne_mage",
        sources=("episode_bot:en005:page_2.jpg",),
        accent_rgb=(249, 115, 22),
        captions={
            "en": "AGGRO!!",
            "de": "AGGRO!!",
            "fr": "AGGRO !!",
            "es": "¡AGRO!!",
            "zh": "OT 救命!!",
            "ko": "어글 튀었다!!",
        },
        tags=("aggro", "help", "mage", "panic"),
    ),
    StickerSpec(
        order=20,
        id="awkward_hide",
        episode_number=3,
        cast_id="gnome_rogue",
        sources=("episode_bot:en003:page_2.jpg",),
        accent_rgb=(71, 85, 105),
        captions={
            "en": "HIDE...",
            "de": "VERSTECKEN...",
            "fr": "CHUT...",
            "es": "ESCONDIDOS...",
            "zh": "裝沒看到...",
            "ko": "못 본 척...",
        },
        tags=("stealth", "hide", "awkward", "rogue"),
    ),
)


STICKERS_UI: dict[str, dict[str, str]] = {
    "en": {
        "nav_label": "Stickers",
        "footer_label": "Reaction stickers",
        "kicker": "FREE REACTION PACK · 20 CHIBI STICKERS",
        "title": "WoW Reaction Sticker Pack",
        "lead": (
            "Copy and paste straight into Discord, X replies, or guild chat. "
            "Includes 20 captioned meme stickers plus 20 clean textless cuts for custom server emojis."
        ),
        "meta_desc": (
            "Free 20-piece chibi MMO reaction sticker pack for Discord emojis, X replies, and guild chat — "
            "OOM, WIPE, NEED 100, and more from SlopWowToon."
        ),
        "tab_captioned": "With Captions",
        "tab_clean": "Clean (No Text)",
        "download_zip": "Download All (.zip)",
        "download_clean_zip": "Download Clean (.zip)",
        "btn_copy": "Copy",
        "btn_save": "PNG",
        "from_ep": "EP.{num:02d} →",
        "usage_note": (
            "512×512 PNG · Free for Discord custom emojis/stickers, X reply memes, and personal guild chat."
        ),
        "toast_copied": "Copied image! Paste directly into Discord or X.",
        "toast_fallback": "Clipboard image copy unavailable here — PNG downloaded instead.",
    },
    "de": {
        "nav_label": "Sticker",
        "footer_label": "Reaktions-Sticker",
        "kicker": "GRATIS REAKTIONS-PAKET · 20 CHIBI-STICKER",
        "title": "WoW Reaktions-Sticker-Paket",
        "lead": (
            "Direkt für Discord, X-Antworten oder Gildenchat kopieren. "
            "Enthält 20 deutsche Meme-Sticker plus 20 saubere Motive ohne Text für Server-Emojis."
        ),
        "meta_desc": (
            "Kostenloses 20-teiliges Chibi-MMO-Sticker-Paket für Discord-Emojis, X-Antworten und Gildenchat — "
            "KEIN MANA, WIPE, BEDARF 100 und mehr von SlopWowToon."
        ),
        "tab_captioned": "Mit Text",
        "tab_clean": "Ohne Text",
        "download_zip": "Alle laden (.zip)",
        "download_clean_zip": "Ohne Text (.zip)",
        "btn_copy": "Kopieren",
        "btn_save": "PNG",
        "from_ep": "EP.{num:02d} →",
        "usage_note": (
            "512×512 PNG · Kostenlos für Discord-Emojis/Sticker, X-Antworten und den Gildenchat."
        ),
        "toast_copied": "Bild kopiert! Direkt in Discord oder X einfügen.",
        "toast_fallback": "Bild-Zwischenablage nicht verfügbar — PNG wurde stattdessen geladen.",
    },
    "fr": {
        "nav_label": "Stickers",
        "footer_label": "Pack de stickers",
        "kicker": "PACK RÉACTION GRATUIT · 20 STICKERS CHIBI",
        "title": "Pack de Stickers Réaction WoW",
        "lead": (
            "Copiez-collez directement sur Discord, dans les réponses X ou le chat de guilde. "
            "Inclut 20 stickers mèmes en français + 20 versions sans texte pour vos émojis de serveur."
        ),
        "meta_desc": (
            "Pack gratuit de 20 stickers réaction chibi MMO pour Discord, X et chat de guilde — "
            "OOM, WIPE, BESOIN 100 et plus par SlopWowToon."
        ),
        "tab_captioned": "Avec texte",
        "tab_clean": "Sans texte",
        "download_zip": "Tout télécharger (.zip)",
        "download_clean_zip": "Pack sans texte (.zip)",
        "btn_copy": "Copier",
        "btn_save": "PNG",
        "from_ep": "EP.{num:02d} →",
        "usage_note": (
            "PNG 512×512 · Gratuit pour les émojis/stickers Discord, les réponses X et le chat de guilde."
        ),
        "toast_copied": "Image copiée ! Collez directement sur Discord ou X.",
        "toast_fallback": "Copie d'image indisponible ici — PNG téléchargé à la place.",
    },
    "es": {
        "nav_label": "Stickers",
        "footer_label": "Pack de stickers",
        "kicker": "PACK DE REACCIÓN GRATIS · 20 STICKERS CHIBI",
        "title": "Pack de Stickers de Reacción WoW",
        "lead": (
            "Copia y pega directo en Discord, respuestas de X o chat de hermandad. "
            "Incluye 20 stickers con memes en español y 20 versiones limpias sin texto para emojis."
        ),
        "meta_desc": (
            "Pack gratuito de 20 stickers chibi de reacción MMO para Discord, X y hermandad — "
            "SIN MANÁ, WIPE, NECESIDAD y más de SlopWowToon."
        ),
        "tab_captioned": "Con texto",
        "tab_clean": "Sin texto",
        "download_zip": "Descargar todo (.zip)",
        "download_clean_zip": "Pack sin texto (.zip)",
        "btn_copy": "Copiar",
        "btn_save": "PNG",
        "from_ep": "EP.{num:02d} →",
        "usage_note": (
            "PNG 512×512 · Gratis para emojis/stickers de Discord, respuestas en X y chat de hermandad."
        ),
        "toast_copied": "¡Imagen copiada! Pégala directo en Discord o X.",
        "toast_fallback": "Copia directa no disponible aquí — se descargó el PNG.",
    },
    "zh": {
        "nav_label": "表情包",
        "footer_label": "反應表情包",
        "kicker": "免費反應表情包 · 20 款 Q 版貼圖",
        "title": "魔獸 Q 版反應表情包",
        "lead": (
            "一鍵複製直接貼到 Discord、X 留言或公會頻道！內含 20 款繁中迷因配字版，"
            "以及 20 款無字純圖版，超適合直接做成公會伺服器表符與貼圖。"
        ),
        "meta_desc": (
            "免費 20 款魔獸 Q 版反應表情包，支援 Discord 貼圖表符、X 回覆與公會聊天 — "
            "沒魔了、滅團啦、需求 100 等 SlopWowToon 原創梗圖。"
        ),
        "tab_captioned": "配字梗圖版",
        "tab_clean": "無字純圖版",
        "download_zip": "打包下載 (.zip)",
        "download_clean_zip": "下載純圖包 (.zip)",
        "btn_copy": "複製圖片",
        "btn_save": "存圖",
        "from_ep": "第 {num:02d} 話 →",
        "usage_note": (
            "512×512 PNG · 免費供 Discord 伺服器貼圖/表符、X 留言與公會聊天使用。"
        ),
        "toast_copied": "已複製圖片！可直接貼到 Discord 或 X 留言。",
        "toast_fallback": "此環境不支援剪貼簿貼圖，已改為直接下載 PNG。",
    },
    "ko": {
        "nav_label": "짤팩",
        "footer_label": "리액션 짤팩",
        "kicker": "무료 디씨콘 스타일 · 20종 SD 리액션 짤팩",
        "title": "와우 SD 리액션 짤팩",
        "lead": (
            "디스코드 이모지·스티커, X 댓글, 길드 채팅에 원클릭 복사해서 바로 붙여넣으세요. "
            "찰진 한국어 짤방 20종과 글자 없는 클린 표정 20종을 모두 제공합니다."
        ),
        "meta_desc": (
            "디스코드·X·길드 채팅용 무료 20종 와우 SD 디씨콘 스타일 리액션 짤팩 — "
            "마나 오링, 전멸각, 주특입 100 등 SlopWowToon 오리지널 짤 모음."
        ),
        "tab_captioned": "대사 짤방",
        "tab_clean": "클린 (글자 없음)",
        "download_zip": "전체 ZIP 받기",
        "download_clean_zip": "클린 ZIP 받기",
        "btn_copy": "복사",
        "btn_save": "PNG",
        "from_ep": "{num:02d}화 보기 →",
        "usage_note": (
            "512×512 PNG · 디스코드 커스텀 이모지/스티커, X 댓글, 개인 길드 채팅에 자유롭게 사용 가능합니다."
        ),
        "toast_copied": "이미지가 복사됐습니다! 디스코드나 X에 바로 붙여넣으세요.",
        "toast_fallback": "이 환경에서는 클립보드 이미지 복사를 지원하지 않아 PNG를 대신 저장했습니다.",
    },
}


REACTION_PACK_CSS = """
/* ---------- DCCon-style Reaction Sticker Pack Page ---------- */
.sticker-hero {
  padding: 40px 0 28px;
  border-bottom: 1px solid var(--border, #e5e5e2);
}

.sticker-kicker {
  margin: 0 0 10px;
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--accent, #1a4be0);
}

.sticker-title {
  margin: 0 0 12px;
  font-size: clamp(28px, 4.4vw, 44px);
  line-height: 1.08;
  letter-spacing: -0.025em;
  color: var(--ink, #141414);
}

.sticker-lead {
  margin: 0 0 22px;
  max-width: 640px;
  font-size: 15px;
  line-height: 1.65;
  color: var(--muted, #5c5f66);
}

.sticker-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.sticker-mode-group {
  display: inline-flex;
  flex-wrap: wrap;
  max-width: 100%;
  border: 1.5px solid var(--ink, #141414);
  border-radius: var(--r-ctrl, 4px);
  overflow: hidden;
  background: #fff;
}

.sticker-mode-btn {
  appearance: none;
  border: 0;
  background: #fff;
  color: var(--ink, #141414);
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  padding: 9px 15px;
  min-height: 40px;
  cursor: pointer;
  transition: background-color 0.14s ease, color 0.14s ease;
}

.sticker-mode-btn + .sticker-mode-btn {
  border-left: 1.5px solid var(--ink, #141414);
}

.sticker-mode-btn[aria-pressed="true"] {
  background: var(--ink, #141414);
  color: #fff;
}

.sticker-zip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.sticker-usage-note {
  margin: 14px 0 0;
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 12px;
  color: var(--muted, #5c5f66);
}

.sticker-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(210px, 100%), 1fr));
  gap: 16px;
  padding: 28px 0 44px;
}

.sticker-card {
  display: flex;
  flex-direction: column;
  border: 1.5px solid var(--ink, #141414);
  border-radius: 6px;
  background: #fff;
  overflow: hidden;
  transition: transform 0.14s ease, box-shadow 0.14s ease;
}

.sticker-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 6px 18px rgba(20, 20, 20, 0.08);
}

.sticker-stage {
  position: relative;
  aspect-ratio: 1 / 1;
  background: #fff;
  padding: 10px;
  border-bottom: 1px solid var(--border, #e5e5e2);
  display: flex;
  align-items: center;
  justify-content: center;
}

.sticker-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
  border-radius: 6px;
}

.sticker-meta {
  padding: 10px 12px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.sticker-head-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.sticker-label {
  font-size: 14px;
  font-weight: 700;
  color: var(--ink, #141414);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sticker-ep-link {
  flex: none;
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 11px;
  font-weight: 600;
  color: var(--accent, #1a4be0);
  text-decoration: none;
}

.sticker-ep-link:hover {
  text-decoration: underline;
}

.sticker-actions {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 6px;
}

.sticker-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 36px;
  padding: 6px 10px;
  border: 1.5px solid var(--ink, #141414);
  border-radius: 4px;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  background: #fff;
  color: var(--ink, #141414);
  transition: background-color 0.14s ease, color 0.14s ease;
}

.sticker-btn-copy {
  background: var(--ink, #141414);
  color: #fff;
}

.sticker-btn-copy:hover {
  background: var(--accent, #1a4be0);
  border-color: var(--accent, #1a4be0);
}

.sticker-btn-save:hover {
  background: var(--surface, #f5f5f3);
}

@media (max-width: 600px) {
  .sticker-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }
  .sticker-stage {
    padding: 6px;
  }
  .sticker-meta {
    padding: 8px 8px 10px;
  }
  .sticker-label {
    font-size: 13px;
  }
}
"""


def _load_sticker_display_font(size: int, locale_code: str) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load the boldest crisp sticker display font for `locale_code`."""
    code = (locale_code or "en").strip().lower()
    if code in ("zh", "ko"):
        return load_font(size, weight="Black", lang=code)

    latin_candidates = (
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    )
    for path in latin_candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, max(12, int(size)))
            except Exception:
                continue
    return load_font(size, weight="Black", lang=code)


def _load_watermark_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, max(10, int(size)))
            except Exception:
                continue
    return load_font(size, weight="Bold", lang="en")


def _extract_source_art(spec: StickerSpec, project_root: Path) -> Image.Image | None:
    """Load, whiten, and tight-crop the highest-resolution available artwork for `spec`."""
    for entry in spec.sources:
        if entry.startswith("episode_bot:"):
            parts = entry.split(":")
            if len(parts) != 3:
                continue
            _, ep_id, page_name = parts
            page_path = project_root / "data" / "en" / "episodes" / ep_id / page_name
            if not page_path.exists():
                continue
            with Image.open(page_path) as raw:
                rgb = raw.convert("RGB")
                x0, y0, x1, y1 = BOT_BOX_RECT
                if rgb.width >= x1 and rgb.height >= y1:
                    crop = rgb.crop((x0 + 8, y0 + 8, x1 - 8, y1 - 8))
                else:
                    crop = rgb
        else:
            src_path = project_root / entry
            if not src_path.exists():
                continue
            with Image.open(src_path) as raw:
                crop = raw.convert("RGB")

        cleaned = clean_white_bg(crop)
        bb = extract_art_bbox(cleaned, threshold=246)
        if bb is not None:
            cleaned = cleaned.crop(bb)
        if cleaned.width >= 24 and cleaned.height >= 24:
            return cleaned
    return None


def _fit_caption_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    locale_code: str,
    max_width: int,
    *,
    max_size: int = 122,
    min_size: int = 58,
    stroke_width: int = 12,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for size in range(max_size, min_size - 1, -4):
        font = _load_sticker_display_font(size, locale_code)
        bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
        if (bbox[2] - bbox[0]) <= max_width:
            return font
    return _load_sticker_display_font(min_size, locale_code)


def render_sticker_png(
    art: Image.Image,
    out_path: Path,
    *,
    caption: str | None = None,
    locale_code: str = "en",
    accent_rgb: tuple[int, int, int] = (20, 20, 20),
    watermark: str = STICKER_WATERMARK_TEXT,
    size: int = STICKER_SIZE,
) -> Path:
    """Render a crisp DCCon-style square reaction sticker PNG with 2x supersampling."""
    ss = STICKER_SUPERSAMPLE
    canvas_sz = int(size) * ss
    canvas = Image.new("RGBA", (canvas_sz, canvas_sz), (*PURE_WHITE, 255))
    draw = ImageDraw.Draw(canvas)

    pad_outer = 22
    border_w = 6
    corner_r = 46

    # 1. Place tight-cropped character artwork large and well-proportioned inside frame
    cleaned = clean_white_bg(art.convert("RGB"))
    inner_top = pad_outer + border_w
    inner_bot = canvas_sz - pad_outer - border_w
    inner_w = canvas_sz - 2 * (pad_outer + border_w)
    inner_h = inner_bot - inner_top

    if caption:
        caption_band = int(canvas_sz * 0.19)
        max_w = int(inner_w * 0.94)
        max_h = inner_h - caption_band - 10
    else:
        max_w = int(inner_w * 0.92)
        max_h = int(inner_h * 0.90)

    scale = min(max_w / max(1, cleaned.width), max_h / max(1, cleaned.height))
    nw = max(1, int(round(cleaned.width * scale)))
    nh = max(1, int(round(cleaned.height * scale)))
    resized = cleaned.resize((nw, nh), Image.Resampling.LANCZOS)

    # Detect whether artwork sits flush on its bottom edge (bust-up cut) vs floating full-body
    bottom_strip = resized.crop((0, max(0, nh - 4), nw, nh))
    bot_is_flush = extract_art_bbox(bottom_strip, threshold=242) is not None and (nw / max(1, nh)) > 0.72

    px = (canvas_sz - nw) // 2
    if caption:
        if bot_is_flush:
            py = inner_bot - nh
        else:
            py = inner_top + caption_band + max(0, (max_h - nh) // 2)
    else:
        if bot_is_flush:
            py = inner_bot - nh
        else:
            py = inner_top + (inner_h - nh) // 2

    art_layer = Image.new("RGBA", (canvas_sz, canvas_sz), (*PURE_WHITE, 255))
    art_layer.paste(resized, (px, py))

    # Clip artwork cleanly to the rounded sticker frame so bottom-flush busts never bleed corners
    frame_mask = Image.new("L", (canvas_sz, canvas_sz), 0)
    mask_draw = ImageDraw.Draw(frame_mask)
    mask_draw.rounded_rectangle(
        (pad_outer, pad_outer, canvas_sz - pad_outer, canvas_sz - pad_outer),
        radius=corner_r,
        fill=255,
    )
    canvas.paste(art_layer, (0, 0), mask=frame_mask)

    # 2. Render bold double-outlined DCCon-style sticker caption above the character
    if caption:
        text = caption.strip()
        stroke_w = 14
        font = _fit_caption_font(
            draw,
            text,
            locale_code,
            max_width=int(inner_w * 0.90),
            max_size=126,
            min_size=56,
            stroke_width=stroke_w,
        )
        tb = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
        tw = tb[2] - tb[0]
        th = tb[3] - tb[1]
        tx = (canvas_sz - tw) // 2 - tb[0]

        # Center caption naturally in the open headspace above the character (avoid giant empty gap on wide cuts)
        avail_top = inner_top + 16
        avail_bot = max(avail_top + th + 4, py - 14)
        ideal_ty = avail_top + (avail_bot - avail_top - th) // 2
        # Keep caption visually anchored in the upper half even for very short wide cuts
        max_ty = inner_top + int(inner_h * 0.22)
        ty = min(ideal_ty, max_ty) - tb[1]

        # Crisp white outer halo keeps caption legible even if hair/hat tips kiss the top band
        draw.text(
            (tx, ty),
            text,
            font=font,
            fill=(*PURE_WHITE, 255),
            stroke_width=stroke_w + 6,
            stroke_fill=(*PURE_WHITE, 255),
        )
        # Hard comic drop shadow
        draw.text(
            (tx + 5, ty + 7),
            text,
            font=font,
            fill=(*INK_BLACK, 170),
            stroke_width=stroke_w,
            stroke_fill=(*INK_BLACK, 170),
        )
        # Crisp black ink outline + vivid accent fill
        draw.text(
            (tx, ty),
            text,
            font=font,
            fill=(*accent_rgb, 255),
            stroke_width=stroke_w,
            stroke_fill=(*INK_BLACK, 255),
        )

    # 3. Subtle bottom-right stealth watermark
    if watermark:
        wm_font = _load_watermark_font(24)
        wb = draw.textbbox((0, 0), watermark, font=wm_font, stroke_width=4)
        ww = wb[2] - wb[0]
        wh = wb[3] - wb[1]
        wx = canvas_sz - pad_outer - 22 - ww - wb[0]
        wy = canvas_sz - pad_outer - 16 - wh - wb[1]
        draw.text(
            (wx, wy),
            watermark,
            font=wm_font,
            fill=(124, 130, 142, 235),
            stroke_width=5,
            stroke_fill=(255, 255, 255, 245),
        )

    # 4. Crisp Sheet & Ink rounded panel border (stays sharp on dark Discord / X backgrounds)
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


def _write_zip_bundle(files: Sequence[Path], zip_path: Path) -> Path:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for f in files:
            if f.exists() and f.is_file():
                zf.write(f, arcname=f.name)
    return zip_path


def _file_qs(path: Path) -> str:
    try:
        if path.exists():
            return f"?v={hashlib.sha256(path.read_bytes()).hexdigest()[:8]}"
    except OSError:
        pass
    return ""


def _pack_signature(locales: Sequence[str]) -> str:
    """Deterministic digest of sticker specs, captions, size, and renderer version."""
    payload = {
        "v": "dccon_v3_nowm",
        "size": STICKER_SIZE,
        "watermark": STICKER_WATERMARK_TEXT,
        "locales": list(locales),
        "specs": [
            {
                "order": s.order,
                "id": s.id,
                "ep": s.episode_number,
                "sources": list(s.sources),
                "accent": list(s.accent_rgb),
                "captions": dict(s.captions),
            }
            for s in CURATED_STICKERS
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def build_reaction_packs(
    project_root: Path,
    *,
    site_dir: Path | None = None,
    locales: Sequence[str] = STICKER_LOCALE_ORDER,
    persist_local_pack: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Generate clean + localized 512x512 reaction stickers and `.zip` packs.

    Uses a deterministic spec signature against `data/reaction_pack/manifest.json` so
    repeated `build-site` calls reuse up-to-date local PNGs in milliseconds unless
    `force=True` or any caption/spec changes.
    """
    project_root = Path(project_root)
    local_root = project_root / "data" / "reaction_pack"
    selected_locales = [c.strip().lower() for c in locales if c.strip().lower() in STICKERS_UI]
    sig = _pack_signature(selected_locales)

    # Fast cache reuse path when local pack matches exact signature and all PNGs exist
    manifest_path = local_root / "manifest.json"
    cached_ok = False
    cached_manifest: dict[str, Any] = {}
    if not force and manifest_path.exists():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if (
                isinstance(loaded, dict)
                and loaded.get("signature") == sig
                and int(loaded.get("sticker_count") or 0) == len(CURATED_STICKERS)
                and set(selected_locales).issubset(set(loaded.get("locales") or []))
            ):
                all_present = True
                for spec in CURATED_STICKERS:
                    if not (local_root / "clean" / f"slopwow_clean_{spec.order:02d}_{spec.id}.png").exists():
                        all_present = False
                        break
                    for code in selected_locales:
                        if not (local_root / code / f"slopwow_{code}_{spec.order:02d}_{spec.id}.png").exists():
                            all_present = False
                            break
                    if not all_present:
                        break
                if all_present:
                    cached_ok = True
                    cached_manifest = loaded
        except Exception:
            cached_ok = False

    if cached_ok:
        clean_site_dir = (Path(site_dir) / "assets" / "stickers" / "clean") if site_dir else None
        clean_zip_rel = ""
        if clean_site_dir is not None:
            clean_site_dir.mkdir(parents=True, exist_ok=True)
            for spec in CURATED_STICKERS:
                fn = f"slopwow_clean_{spec.order:02d}_{spec.id}.png"
                shutil.copy2(local_root / "clean" / fn, clean_site_dir / fn)
            cz = local_root / "clean" / "slopwow_stickers_clean.zip"
            if cz.exists():
                shutil.copy2(cz, clean_site_dir / cz.name)
            else:
                _write_zip_bundle(
                    [clean_site_dir / f"slopwow_clean_{s.order:02d}_{s.id}.png" for s in CURATED_STICKERS],
                    clean_site_dir / "slopwow_stickers_clean.zip",
                )
            clean_zip_rel = "assets/stickers/clean/slopwow_stickers_clean.zip"

        locale_outputs: dict[str, dict[str, Any]] = {}
        for code in selected_locales:
            loc_site_dir = (Path(site_dir) / code / "assets" / "stickers") if site_dir else None
            if loc_site_dir is not None:
                loc_site_dir.mkdir(parents=True, exist_ok=True)
            items_payload: list[dict[str, Any]] = []
            for spec in CURATED_STICKERS:
                caption = spec.captions.get(code, spec.captions["en"])
                fname = f"slopwow_{code}_{spec.order:02d}_{spec.id}.png"
                clean_fname = f"slopwow_clean_{spec.order:02d}_{spec.id}.png"
                src_png = local_root / code / fname
                if loc_site_dir is not None:
                    shutil.copy2(src_png, loc_site_dir / fname)
                site_png = (loc_site_dir / fname) if loc_site_dir is not None else src_png
                clean_png = (
                    (clean_site_dir / clean_fname)
                    if clean_site_dir is not None
                    else (local_root / "clean" / clean_fname)
                )
                items_payload.append(
                    {
                        "order": spec.order,
                        "id": spec.id,
                        "episode_number": spec.episode_number,
                        "cast_id": spec.cast_id,
                        "caption": caption,
                        "captioned_src": f"assets/stickers/{fname}{_file_qs(site_png)}",
                        "captioned_download": fname,
                        "clean_src": f"../assets/stickers/clean/{clean_fname}{_file_qs(clean_png)}",
                        "clean_download": clean_fname,
                    }
                )
            zip_name = f"slopwow_stickers_{code}.zip"
            zip_href = ""
            if loc_site_dir is not None:
                lz = local_root / code / zip_name
                if lz.exists():
                    shutil.copy2(lz, loc_site_dir / zip_name)
                else:
                    _write_zip_bundle(
                        [loc_site_dir / f"slopwow_{code}_{s.order:02d}_{s.id}.png" for s in CURATED_STICKERS],
                        loc_site_dir / zip_name,
                    )
                zip_href = f"assets/stickers/{zip_name}"
            locale_outputs[code] = {
                "count": len(items_payload),
                "zip_href": zip_href,
                "clean_zip_href": f"../{clean_zip_rel}" if clean_zip_rel else "",
                "items": items_payload,
            }
        return {"manifest": cached_manifest, "locales": locale_outputs}

    extracted: list[tuple[StickerSpec, Image.Image]] = []
    skipped_ids: list[str] = []
    for spec in CURATED_STICKERS:
        art = _extract_source_art(spec, project_root)
        if art is None:
            skipped_ids.append(spec.id)
            continue
        extracted.append((spec, art))

    manifest_items: list[dict[str, Any]] = []
    clean_files: list[Path] = []
    clean_site_dir = (Path(site_dir) / "assets" / "stickers" / "clean") if site_dir else None
    clean_local_dir = (local_root / "clean") if persist_local_pack else None

    if clean_site_dir is not None:
        clean_site_dir.mkdir(parents=True, exist_ok=True)
    if clean_local_dir is not None:
        clean_local_dir.mkdir(parents=True, exist_ok=True)

    for spec, art in extracted:
        fname = f"slopwow_clean_{spec.order:02d}_{spec.id}.png"
        target_primary = (clean_local_dir / fname) if clean_local_dir is not None else (clean_site_dir / fname)  # type: ignore[operator]
        render_sticker_png(
            art,
            target_primary,
            caption=None,
            locale_code="en",
            accent_rgb=spec.accent_rgb,
        )
        if clean_site_dir is not None and clean_local_dir is not None:
            shutil.copy2(target_primary, clean_site_dir / fname)
        clean_files.append(clean_site_dir / fname if clean_site_dir is not None else target_primary)

        manifest_items.append(
            {
                "order": spec.order,
                "id": spec.id,
                "episode_number": spec.episode_number,
                "cast_id": spec.cast_id,
                "clean_filename": fname,
                "captions": dict(spec.captions),
                "tags": list(spec.tags),
            }
        )

    clean_zip_rel = ""
    if clean_site_dir is not None and clean_files:
        clean_zip = _write_zip_bundle(clean_files, clean_site_dir / "slopwow_stickers_clean.zip")
        clean_zip_rel = f"assets/stickers/clean/{clean_zip.name}"
    if clean_local_dir is not None and clean_files:
        local_clean_files = [clean_local_dir / f.name for f in clean_files]
        _write_zip_bundle(local_clean_files, clean_local_dir / "slopwow_stickers_clean.zip")

    locale_outputs: dict[str, dict[str, Any]] = {}
    for code in selected_locales:
        loc_site_dir = (Path(site_dir) / code / "assets" / "stickers") if site_dir else None
        loc_local_dir = (local_root / code) if persist_local_pack else None
        if loc_site_dir is not None:
            loc_site_dir.mkdir(parents=True, exist_ok=True)
        if loc_local_dir is not None:
            loc_local_dir.mkdir(parents=True, exist_ok=True)

        rendered_paths: list[Path] = []
        items_payload: list[dict[str, Any]] = []
        for spec, art in extracted:
            caption = spec.captions.get(code, spec.captions["en"])
            fname = f"slopwow_{code}_{spec.order:02d}_{spec.id}.png"
            clean_fname = f"slopwow_clean_{spec.order:02d}_{spec.id}.png"
            target_primary = (loc_local_dir / fname) if loc_local_dir is not None else (loc_site_dir / fname)  # type: ignore[operator]
            render_sticker_png(
                art,
                target_primary,
                caption=caption,
                locale_code=code,
                accent_rgb=spec.accent_rgb,
            )
            if loc_site_dir is not None and loc_local_dir is not None:
                shutil.copy2(target_primary, loc_site_dir / fname)
            site_png = (loc_site_dir / fname) if loc_site_dir is not None else target_primary
            clean_png = (clean_site_dir / clean_fname) if clean_site_dir is not None else (clean_local_dir / clean_fname)  # type: ignore[operator]
            rendered_paths.append(site_png)
            items_payload.append(
                {
                    "order": spec.order,
                    "id": spec.id,
                    "episode_number": spec.episode_number,
                    "cast_id": spec.cast_id,
                    "caption": caption,
                    "captioned_src": f"assets/stickers/{fname}{_file_qs(site_png)}",
                    "captioned_download": fname,
                    "clean_src": f"../assets/stickers/clean/{clean_fname}{_file_qs(clean_png)}",
                    "clean_download": clean_fname,
                }
            )

        zip_name = f"slopwow_stickers_{code}.zip"
        zip_href = ""
        if loc_site_dir is not None and rendered_paths:
            _write_zip_bundle(rendered_paths, loc_site_dir / zip_name)
            zip_href = f"assets/stickers/{zip_name}"
        if loc_local_dir is not None and rendered_paths:
            local_pngs = [loc_local_dir / p.name for p in rendered_paths]
            _write_zip_bundle(local_pngs, loc_local_dir / zip_name)

        locale_outputs[code] = {
            "count": len(items_payload),
            "zip_href": zip_href,
            "clean_zip_href": f"../{clean_zip_rel}" if clean_zip_rel else "",
            "items": items_payload,
        }

    manifest = {
        "signature": sig,
        "sticker_count": len(extracted),
        "skipped_ids": skipped_ids,
        "locales": selected_locales,
        "items": manifest_items,
    }
    if persist_local_pack:
        local_root.mkdir(parents=True, exist_ok=True)
        (local_root / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    return {
        "manifest": manifest,
        "locales": locale_outputs,
    }


def render_stickers_page_html(
    *,
    locale_code: str,
    html_lang: str,
    site_name: str,
    ep_prefix: str,
    available_episode_numbers: set[int],
    pack_data: Mapping[str, Any],
    head_meta_html: str,
    head_assets_html: str,
    nav_html: str,
    footer_html: str,
    en_js_src: str,
    embedded_json: str,
    ad_slot_html: str = "",
) -> str:
    """Render one localized `stickers.html` page in the Sheet & Ink design system."""
    ui = STICKERS_UI.get(locale_code, STICKERS_UI["en"])
    items = list(pack_data.get("items") or [])
    zip_href = str(pack_data.get("zip_href") or "")
    clean_zip_href = str(pack_data.get("clean_zip_href") or "")

    cards_html: list[str] = []
    for item in items:
        ep_num = int(item["episode_number"])
        ep_href = f"episodes/{ep_prefix}{ep_num:03d}.html" if ep_num in available_episode_numbers else "index.html"
        ep_label = ui["from_ep"].format(num=ep_num)
        cap = str(item["caption"])
        cap_src = str(item["captioned_src"])
        cap_dl = str(item["captioned_download"])
        clean_src = str(item["clean_src"])
        clean_dl = str(item["clean_download"])
        cards_html.append(
            f"""
            <article class="sticker-card" data-sticker-id="{html.escape(str(item['id']))}">
              <div class="sticker-stage">
                <img
                  class="sticker-img js-sticker-img"
                  src="{html.escape(cap_src)}"
                  data-captioned-src="{html.escape(cap_src)}"
                  data-clean-src="{html.escape(clean_src)}"
                  alt="{html.escape(cap)} — {html.escape(site_name)} sticker"
                  width="512"
                  height="512"
                  loading="lazy"
                  decoding="async"
                >
              </div>
              <div class="sticker-meta">
                <div class="sticker-head-row">
                  <span class="sticker-label">{html.escape(cap)}</span>
                  <a class="sticker-ep-link" href="{html.escape(ep_href)}">{html.escape(ep_label)}</a>
                </div>
                <div class="sticker-actions">
                  <button
                    type="button"
                    class="sticker-btn sticker-btn-copy js-copy-sticker"
                    data-captioned-src="{html.escape(cap_src)}"
                    data-clean-src="{html.escape(clean_src)}"
                    data-captioned-dl="{html.escape(cap_dl)}"
                    data-clean-dl="{html.escape(clean_dl)}"
                  >{html.escape(ui['btn_copy'])}</button>
                  <a
                    class="sticker-btn sticker-btn-save js-save-sticker"
                    href="{html.escape(cap_src)}"
                    download="{html.escape(cap_dl)}"
                    data-captioned-src="{html.escape(cap_src)}"
                    data-clean-src="{html.escape(clean_src)}"
                    data-captioned-dl="{html.escape(cap_dl)}"
                    data-clean-dl="{html.escape(clean_dl)}"
                  >{html.escape(ui['btn_save'])}</a>
                </div>
              </div>
            </article>
            """.strip()
        )

    zip_buttons: list[str] = []
    if zip_href:
        zip_buttons.append(
            f'<a class="btn btn-primary" href="{html.escape(zip_href)}" download>{html.escape(ui["download_zip"])}</a>'
        )
    if clean_zip_href:
        zip_buttons.append(
            f'<a class="btn btn-secondary" href="{html.escape(clean_zip_href)}" download>{html.escape(ui["download_clean_zip"])}</a>'
        )

    toast_copied_js = json.dumps(ui["toast_copied"], ensure_ascii=False)
    toast_fallback_js = json.dumps(ui["toast_fallback"], ensure_ascii=False)

    inline_js = f"""
<script>
(function () {{
  var mode = "captioned";
  var copiedMsg = {toast_copied_js};
  var fallbackMsg = {toast_fallback_js};

  function showToast(msg) {{
    var el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    el.classList.add("is-visible");
    clearTimeout(window.__slopStickerToast);
    window.__slopStickerToast = setTimeout(function () {{
      el.classList.remove("is-visible");
      el.hidden = true;
    }}, 2600);
  }}

  function applyMode(nextMode) {{
    mode = nextMode === "clean" ? "clean" : "captioned";
    document.querySelectorAll(".js-sticker-mode").forEach(function (btn) {{
      btn.setAttribute("aria-pressed", btn.dataset.mode === mode ? "true" : "false");
    }});
    document.querySelectorAll(".js-sticker-img").forEach(function (img) {{
      img.src = mode === "clean" ? img.dataset.cleanSrc : img.dataset.captionedSrc;
    }});
    document.querySelectorAll(".js-save-sticker").forEach(function (a) {{
      a.href = mode === "clean" ? a.dataset.cleanSrc : a.dataset.captionedSrc;
      a.setAttribute("download", mode === "clean" ? a.dataset.cleanDl : a.dataset.captionedDl);
    }});
  }}

  document.querySelectorAll(".js-sticker-mode").forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      applyMode(btn.dataset.mode);
    }});
  }});

  function triggerDownload(url, filename) {{
    var a = document.createElement("a");
    a.href = url;
    a.download = filename || "slopwow_sticker.png";
    document.body.appendChild(a);
    a.click();
    a.remove();
  }}

  document.querySelectorAll(".js-copy-sticker").forEach(function (btn) {{
    btn.addEventListener("click", async function () {{
      var src = mode === "clean" ? btn.dataset.cleanSrc : btn.dataset.captionedSrc;
      var dl = mode === "clean" ? btn.dataset.cleanDl : btn.dataset.captionedDl;
      try {{
        if (!navigator.clipboard || typeof ClipboardItem === "undefined") {{
          throw new Error("clipboard-unsupported");
        }}
        var res = await fetch(src);
        if (!res.ok) throw new Error("fetch-failed");
        var blob = await res.blob();
        if (blob.type !== "image/png") {{
          blob = new Blob([blob], {{ type: "image/png" }});
        }}
        await navigator.clipboard.write([new ClipboardItem({{ "image/png": blob }})]);
        showToast(copiedMsg);
      }} catch (err) {{
        triggerDownload(src, dl);
        showToast(fallbackMsg);
      }}
    }});
  }});
}})();
</script>
""".strip()

    return f"""<!DOCTYPE html>
<html lang="{html.escape(html_lang)}" data-type="product">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{html.escape(ui['title'])} | {html.escape(site_name)}</title>
{head_meta_html}
{head_assets_html}
</head>
<body data-page="stickers">
  {nav_html}

  <main id="main-content" class="wrap">
    <section class="sticker-hero">
      <p class="sticker-kicker">{html.escape(ui['kicker'])}</p>
      <h1 class="sticker-title">{html.escape(ui['title'])}</h1>
      <p class="sticker-lead">{html.escape(ui['lead'])}</p>
      <div class="sticker-toolbar">
        <div class="sticker-mode-group" role="group" aria-label="Sticker style">
          <button type="button" class="sticker-mode-btn js-sticker-mode" data-mode="captioned" aria-pressed="true">{html.escape(ui['tab_captioned'])} ({len(items)})</button>
          <button type="button" class="sticker-mode-btn js-sticker-mode" data-mode="clean" aria-pressed="false">{html.escape(ui['tab_clean'])} ({len(items)})</button>
        </div>
        <div class="sticker-zip-row">
          {''.join(zip_buttons)}
        </div>
      </div>
      <p class="sticker-usage-note">{html.escape(ui['usage_note'])}</p>
    </section>

    <section class="sticker-grid" aria-label="{html.escape(ui['title'])}">
      {''.join(cards_html)}
    </section>

    {ad_slot_html}
  </main>

  {footer_html}

  <script>window.__SLOPWOW_EN__ = {embedded_json};</script>
  <script src="{html.escape(en_js_src)}"></script>
  {inline_js}
</body>
</html>
"""
