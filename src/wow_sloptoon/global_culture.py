"""Cross-cultural WoW gaming culture registry, lean creative-freedom prompts, and locale-aware script audits.

Designed around two non-negotiable comic pillars across all 6 global editions
(`en`, `de`, `fr`, `es`, `zh`, `ko`):
1. Zero-Context God-Story: A reader who never saw the original thread grasps the
   setup, escalation, twist, and punchline in seconds.
2. Instant-Read Visual Storytelling: Pose, silhouette, eye-line, props, and chibi
   expression tell each beat BEFORE a single speech bubble is read.

Prompts stay deliberately lean (core principles only — no suffocating micro-rule walls)
so storytellers and image models keep full creative range.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import re
from typing import Any, Mapping, Sequence
import unicodedata

from wow_sloptoon.cast import CAST_BIBLE, canonical_cast_name, resolve_cast_member
from wow_sloptoon.models import EpisodeScript


@dataclass(frozen=True)
class CultureProfile:
    """Regional WoW community culture, native gamer glossary, slang, and bubble budget."""

    code: str
    region_name: str
    language_name: str
    flagship_communities: tuple[str, ...]
    humor_dna: str
    voice_rule: str
    wow_glossary: Mapping[str, str]
    max_bubble_chars: int
    ideal_bubble_chars: tuple[int, int]
    community_slang: tuple[str, ...] = ()
    avoid_formal_note: str = ""


CULTURE_PROFILES: dict[str, CultureProfile] = {
    "en": CultureProfile(
        code="en",
        region_name="North America & EU-English",
        language_name="English",
        flagship_communities=(
            "Blizzard US/EU-EN Forums (WoW Forever)",
            "r/classicwow",
            "r/wow",
        ),
        humor_dna="Dry deadpan setups, blunt party-chat escalations, Classic+ dungeon & world PvP karma.",
        voice_rule="Sound like live dungeon/Discord banter — crisp, punchy, zero stiff exposition.",
        wow_glossary={
            "need_greed": "Need / Greed",
            "wipe": "wipe",
            "oom": "OOM",
            "aggro": "aggro / pull",
            "tank": "tank",
            "healer": "healer",
            "hearthstone": "hearth / bubble-hearth",
            "dungeon": "dungeon / pug",
            "ninja": "ninja loot",
            "pvp_gank": "world PvP gank / reverse-killed",
            "vanish_feign": "Vanish / Feign Death",
        },
        max_bubble_chars=78,
        ideal_bubble_chars=(24, 62),
        community_slang=("pug", "OOM", "LoS", "BiS", "BoP", "lock", "warr", "pally", "huntard", "tank diff", "bubble-hearth", "ninja"),
        avoid_formal_note="Never sound like polite customer support or an essay; write blunt Discord/party chat.",
    ),
    "de": CultureProfile(
        code="de",
        region_name="DACH (Germany / Austria / Switzerland)",
        language_name="Deutsch",
        flagship_communities=(
            "Blizzard EU-DE Forums",
            "buffed.de / DACH WoW",
        ),
        humor_dna="Dry bureaucratic deadpan meets blunt dungeon realism and exasperated understatement.",
        voice_rule="Natural German gamer speech (Anglicisms like Tank, Pull, Wipe, OOM, Skip stay natural; never stiff textbook prose).",
        wow_glossary={
            "need_greed": "Bedarf / Gier",
            "wipe": "Wipe",
            "oom": "OOM (kein Mana)",
            "aggro": "Aggro / Pull",
            "tank": "Tank",
            "healer": "Heiler",
            "hearthstone": "Ruhestein",
            "dungeon": "Instanz / Dungeon / Random-Gruppe",
            "ninja": "Ninja-Loot",
            "pvp_gank": "Open-PvP Gank / zerlegt",
            "vanish_feign": "Verschwinden / Totstellen",
        },
        max_bubble_chars=84,
        ideal_bubble_chars=(26, 68),
        community_slang=("DD", "Inze/Ini", "porten", "pullen", "wipen", "rezzen", "kicken", "Hexer", "Schami", "Dudu", "Angstblase", "Alter/Ey"),
        avoid_formal_note="ALWAYS use informal 'du' — NEVER polite 'Sie' or stiff textbook German.",
    ),
    "fr": CultureProfile(
        code="fr",
        region_name="Francophone (France / Belgium / Quebec)",
        language_name="Français",
        flagship_communities=(
            "Blizzard EU-FR Forums",
            "JudgeHype",
            "Mamytwink",
        ),
        humor_dna="Sharp irony, dramatic exasperation, and quick theatrical punchlines in PU (pick-up) groups.",
        voice_rule="Lively spoken French gamer chat (natural PU, aggro, wipe, OOM, skip; avoid overly formal literary phrasing).",
        wow_glossary={
            "need_greed": "Besoin / Cupi",
            "wipe": "wipe",
            "oom": "OOM (plus de mana)",
            "aggro": "aggro / pull",
            "tank": "tank",
            "healer": "heal / soigneur",
            "hearthstone": "Pierre de foyer / Bulle-Pierre",
            "dungeon": "donjon / PU",
            "ninja": "ninja loot",
            "pvp_gank": "gank PvP sauvage / retourné",
            "vanish_feign": "Disparition / Feindre la mort",
        },
        max_bubble_chars=84,
        ideal_bubble_chars=(26, 68),
        community_slang=("pex/pexer", "DJ", "PU", "HL", "stuff", "TP", "cupi", "Démo", "Drood", "Fufu", "Chamy", "bulle-PdF", "mdr"),
        avoid_formal_note="ALWAYS use informal 'tu' for 1-on-1 banter ('vous' ONLY when addressing multiple teammates); never stiff literary French.",
    ),
    "es": CultureProfile(
        code="es",
        region_name="Hispanic (Spain & Latin America)",
        language_name="Español",
        flagship_communities=(
            "Blizzard EU-ES Forums",
            "Blizzard US-LATAM Forums",
            "AlterTime",
        ),
        humor_dna="Expressive warm banter, quick comedic escalation, and punchy dungeon roasts.",
        voice_rule="Clean, lively Spanish gamer speech readable in both Spain and LATAM (natural wipe, agro, tank, skip; skip overly local slang).",
        wow_glossary={
            "need_greed": "Necesidad / Codicia",
            "wipe": "wipe",
            "oom": "sin maná (OOM)",
            "aggro": "agro / pull",
            "tank": "tanque",
            "healer": "healer / sanador",
            "hearthstone": "Piedra de hogar / Pompa-Piedra",
            "dungeon": "mazmorra",
            "ninja": "ninja / ninjeo",
            "pvp_gank": "gankeo PvP / humillado",
            "vanish_feign": "Esfumarse / Fingir muerte",
        },
        max_bubble_chars=82,
        ideal_bubble_chars=(24, 66),
        community_slang=("mazmo", "pullear", "wipear", "ninjear", "levear", "TP", "pompa", "manco", "Caza", "Chami", "Sacer", "jaja"),
        avoid_formal_note="ALWAYS use informal 'tú' — NEVER polite 'usted' or stiff translated phrasing.",
    ),
    "zh": CultureProfile(
        code="zh",
        region_name="Traditional Chinese (TW / HK — Mainland readable)",
        language_name="繁體中文",
        flagship_communities=(
            "PTT WOW",
            "Bahamut 巴哈姆特",
            "Blizzard TW Forums",
        ),
        humor_dna="Crisp roast-style gamer humor, deadpan realization, and classic WoW Forever dungeon/PvP pain.",
        voice_rule=(
            "Write natural Traditional Chinese (繁體中文) using standard Blizzard TW terms that Mainland WoW players "
            "also understand instantly (滅團, 沒魔, 需求/貪婪, 爐石, 黑裝, 野外PvP, 小藍胖); avoid hyper-obscure local puns."
        ),
        wow_glossary={
            "need_greed": "需求 / 貪婪",
            "wipe": "滅團",
            "oom": "沒魔 (OOM)",
            "aggro": "引怪 / OT",
            "tank": "坦克",
            "healer": "補師",
            "hearthstone": "爐石 / 無敵爐石",
            "dungeon": "副本 / 野團",
            "ninja": "黑裝 / 忍者",
            "pvp_gank": "野外偷襲反殺",
            "vanish_feign": "消失 / 假死",
        },
        max_bubble_chars=34,
        ideal_bubble_chars=(12, 26),
        community_slang=("打本/刷本", "野團", "OT", "沒魔", "卡視角", "拉人", "放生", "跳車", "黑裝", "小D", "藍胖", "無敵爐石", "笑死/傻眼"),
        avoid_formal_note="Use natural TW/HK spoken gamer Traditional Chinese (Mainland readable) with casual particles (欸/啦/喔/耶); never stiff literary honorifics.",
    ),
    "ko": CultureProfile(
        code="ko",
        region_name="Korea (WoW Forever Global Edition)",
        language_name="한국어",
        flagship_communities=(
            "DCInside wowforever",
            "Blizzard KR Forums",
        ),
        humor_dna="2-second party-chat sarcasm, sudden reality checks (현타), and blunt deadpan punchlines.",
        voice_rule="Sound like real Korean WoW Forever party chat — crisp 1–2 line banter, zero translationese, zero robotic narration.",
        wow_glossary={
            "need_greed": "입찰 / 차비 (주특입)",
            "wipe": "전멸",
            "oom": "마나 오링",
            "aggro": "어글 / 풀링",
            "tank": "탱커 (전탱 / 보기 / 곰탱)",
            "healer": "힐러",
            "hearthstone": "귀환석 / 무적귀환",
            "dungeon": "인던 / 막공",
            "ninja": "닌자",
            "pvp_gank": "필드 선빵 역관광",
            "vanish_feign": "칼소멸 / 죽척",
        },
        max_bubble_chars=38,
        ideal_bubble_chars=(14, 30),
        community_slang=("인던", "막공", "전탱/보기/회드/고흑/악흑", "어글", "애드", "오링", "물탐", "주특입/차비", "보축/천보", "파추/칼추방", "물빵", "현타/억까"),
        avoid_formal_note="Write natural Korean WoW party-chat banter; never stiff AI narration ('~하였습니다', '~하는 상황입니다').",
    ),
}


# ---------------------------------------------------------------------------
# Lean, High-Freedom Creative Prompts (Core Principles Only — Zero Rule Walls)
# ---------------------------------------------------------------------------

GLOBAL_STORY_PRINCIPLES = """Adapt a real WoW Forever (Classic+) community moment into a 4–6 panel chibi comedy webtoon (`SlopWowToon`) for players worldwide (NO Hardcore / 1-life / 專家模式 / 하드코어 — Hardcore is not released in WoW Forever). Keep creative freedom high — direct story & acting, not rigid checklists:

1. **Zero-Context God-Story (Original Sloptoon Boomerang Arc)**: A reader who never saw the thread must laugh in 10 seconds:
   Casual Hook (innocent boast/expectation) → Absurd Escalation → Tonal Whiplash (deadpan drop/betrayal) → Silent Freeze-Frame (`wordless=True`, 1-second pause) → Boomerang Punchline (callback to Cut 1 + dry zinger).
2. **Visual Metaphor & Instant-Read Cuts**: Turn game mechanics and blunders into literal cartoon visuals (props, scale gags, eye-line, physical comedy) — never talking heads explaining rules. Mix shot scales naturally (wide visual gag, waist-up, OTS, tight bust-up, back-view aftermath; no stiff standing clones).
3. **Personality Collision & Native Voice**: Collide chaotic energy with a dry deadpan straight-man. Keep bubbles to 1–2 short lines (1 speaker per bubble); move niche WoW spells/items/rules to a corner `item_tooltip` explainer card.
4. **Universal & Anonymous**: Class/role names only — zero real handles, `u/...`, guild tags, server drama, or local puns.
5. **Cast & Stage**: 4–6 cuts (max 7), 1–2 cast/cut (max 4/episode) from our 9 2.5-head SD heroes on pure `#FFFFFF` (Dwarf Hunter + Baby Bear; Human Warlock + floating purple Voidwalker, never an imp)."""


GLOBAL_LOCALIZATION_PRINCIPLES = """Adapt this finalized 4–6 panel WoW comic storyboard into hilarious native dialogue for each target culture.

Core craft:
1. **Transcreate, Don't Translate**: Rewrite jokes, deadpan timing, and Cut-1→Finale callbacks so they sound like real WoW players on that region's server — never stiff literal translation.
2. **Short 1–2 Line Bubbles**: Stay snappy within each language's bubble budget (1 speaker per bubble; keep `wordless=True` cuts silent). Keep niche mechanic explanations inside `tooltips`, never inside speech bubbles.
3. **Authentic Regional WoW Terms**: Use real regional in-game terminology (for `zh`, clean Traditional Chinese 繁體中文 immediately readable by TW, HK, and Mainland players alike).
4. **Zero Thread/Platform Leakage**: Never mention Reddit, `u/`, `r/`, DCInside, or real player names in comic dialogue."""


def _compact_cast_roster() -> str:
    """One-line-per-hero cast cheat sheet (~550 chars total)."""
    en_labels: dict[str, str] = {
        "orc_warrior": "Orc Warrior [Horde] — charge-first tank, proud yet easily flustered",
        "undead_paladin": "Undead Paladin [Horde] — perpetually tired deadpan tank",
        "gnome_rogue": "Gnome Rogue [Alliance] — chaotic prankster who hits Vanish first",
        "dwarf_hunter": "Dwarf Hunter [Alliance] (+ Baby Bear pet) — chill ranged wildcard, Feign Death pro",
        "troll_shaman": "Troll Shaman [Horde] — loud play-by-play hype commentator",
        "tauren_druid": "Tauren Druid [Horde] — soft-hearted healer pushed to the edge",
        "nightelf_priest": "Night Elf Priest [Alliance] — polite healer who smiles while letting you die",
        "human_warlock": "Human Warlock [Alliance] (+ purple Voidwalker pet) — earnest goth summon-taxi",
        "skyborne_mage": "Skyborne Mage [Neutral] — proud water-vending-machine caster",
    }
    lines = ["Cast (use canonical Korean IDs in JSON `characters`/`speaker`, e.g. '오크 전사'):"]
    for member in CAST_BIBLE:
        desc = en_labels.get(member.id, f"{member.id} [{member.faction}]")
        lines.append(f"- {member.name} ({member.id}): {desc}")
    return "\n".join(lines)


def build_global_story_prompt(
    *,
    title: str,
    body: str,
    community: str,
    source_lang: str = "en",
    comments: Sequence[str] = (),
    episode_number: int = 1,
    source_id: str = "global001",
    source_url: str = "",
    target_lang: str = "en",
) -> str:
    """Build a compact, creative-freedom prompt turning any global WoW post into a storyboard script."""
    target_lang = normalize_locale_code(target_lang)
    if target_lang not in CULTURE_PROFILES:
        raise ValueError(f"Unsupported target_lang: {target_lang!r}")
    profile = CULTURE_PROFILES[target_lang]
    top_comments = "\n".join(f"- {c.strip()}" for c in comments[:6] if c and c.strip())
    comments_block = top_comments or "(none)"
    body_clean = (body or "").strip() or "(title-only cue — build a vivid self-contained scene)"

    return (
        f"{GLOBAL_STORY_PRINCIPLES}\n\n"
        f"Target voice: {profile.language_name} ({profile.region_name}) — {profile.humor_dna} "
        f"{profile.voice_rule} Ideal bubble length: {profile.ideal_bubble_chars[0]}–{profile.ideal_bubble_chars[1]} chars.\n\n"
        f"{_compact_cast_roster()}\n\n"
        f"=== Source Story ({community} | {source_lang}) ===\n"
        f"Title: {title.strip()}\n"
        f"Body:\n{body_clean[:1800]}\n\n"
        f"Notable community replies (distill funny context only, never break the 4th wall):\n{comments_block}\n\n"
        f"Output valid `EpisodeScript` JSON (`episode_number={episode_number}`, `source_post_no={json.dumps(source_id)}`, "
        f"`source_url={json.dumps(source_url)}`). Write concise English `visual_prompt` (2–3 vivid sentences of camera, "
        f"acting, eye-line, expression, and key prop on pure #FFFFFF — no costume boilerplate)."
    )


def build_global_localization_prompt(
    master_script: EpisodeScript,
    *,
    target_locales: Sequence[str] | None = None,
) -> str:
    """Build a compact simultaneous multi-culture transcreation prompt for 1-draw -> N-language publishing."""
    locales = [normalize_locale_code(c) for c in (target_locales or CULTURE_PROFILES.keys())]
    unknown = [c for c in locales if c not in CULTURE_PROFILES]
    if unknown:
        raise ValueError(f"Unsupported target locale(s): {unknown}")

    locale_guides: list[str] = []
    for code in locales:
        prof = CULTURE_PROFILES[code]
        terms = ", ".join(f"{k}={v}" for k, v in list(prof.wow_glossary.items())[:7])
        slang = ", ".join(prof.community_slang)
        locale_guides.append(
            f"- `{code}` ({prof.language_name}, max {prof.max_bubble_chars} chars/bubble): "
            f"{prof.humor_dna} {prof.voice_rule} {prof.avoid_formal_note} "
            f"Terms: {terms}. Community slang: {slang}."
        )

    beats: list[str] = []
    for cut in sorted(master_script.cuts, key=lambda c: c.cut_index):
        if cut.wordless:
            beats.append(f"Cut {cut.cut_index} [SILENT CLOSE-UP]: {cut.visual_prompt}")
        else:
            tip = f" | tooltip={cut.item_tooltip.item_name}" if cut.item_tooltip else ""
            beats.append(
                f"Cut {cut.cut_index} ({cut.speaker}): {cut.dialogue!r} | visual: {cut.visual_prompt}{tip}"
            )

    return (
        f"{GLOBAL_LOCALIZATION_PRINCIPLES}\n\n"
        f"Target cultures:\n" + "\n".join(locale_guides) + "\n\n"
        f"=== Master Storyboard ===\n"
        f"Title: {master_script.source_title}\n"
        f"Subtitle: {master_script.subtitle}\n"
        + "\n".join(beats)
        + "\n\nReturn a JSON object keyed by locale code with `title`, `subtitle`, `x_hook`, `cuts` (by cut_index), "
        "and localized `tooltips` where present."
    )


# ---------------------------------------------------------------------------
# Locale-Aware Global Script Auditor (Encodes Real Structural Invariants Only)
# ---------------------------------------------------------------------------

# Parenthetical/bracketed dual-speaker hack across all 6 scripts (ASCII `:` or full-width `：`),
# excluding numeric timestamps like `(20:06)` by requiring at least one Unicode letter/ideograph.
_DUAL_SPEAKER_PAREN_RE = re.compile(
    r"[\(\[（]\s*(?=[^\d\W_:])([^\W\d_][\w\s'’-]{0,18})\s*[:：]\s*([^)\]）]{2,})[\)\]）]"
)
_LINE_SPEAKER_PREFIX_RE = re.compile(
    r"^\s*([^\W\d_][\w'’-]{0,12}(?:\s+[^\W\d_][\w'’-]{0,10})?)\s*[:：]\s*\S+"
)
_REDDIT_USER_RE = re.compile(r"(?:^|[\s(])/?u/[A-Za-z0-9_-]{3,}", re.IGNORECASE)
_REDDIT_META_RE = re.compile(r"\b(?:r/[A-Za-z0-9_]{2,}|upvote[sd]?|downvote[sd]?|karma\s+farm|subreddit)\b", re.IGNORECASE)
_GUILD_TAG_RE = re.compile(r"<[가-힣A-Za-z0-9_ ]{2,20}>")
_GLOBAL_FORBIDDEN_KR_GALLERY_RE = re.compile(
    r"(?:dcinside|포에버갤|디시인사이드|개념글|념글|\binven\b|인벤)",
    re.IGNORECASE,
)
_GLOBAL_FORBIDDEN_HARDCORE_RE = re.compile(
    r"(?:\b(?:hardcore|wowhardcore|self[- ]found|mak'?gora|permadeath|we\s+go\s+agane)\b|하드코어|專家模式)",
    re.IGNORECASE,
)
_KO_GLOBAL_FORBIDDEN_LABEL_RE = re.compile(r"(?:역수출|레딧)")
_HANGUL_RE = re.compile(r"[가-힣]")
_IMP_RE = re.compile(
    r"(?:임프|小鬼|\b(?:imp|imps|wichtel|diablotins?|diablillos?)\b)",
    re.IGNORECASE,
)
_DWARF_BEARD_RE = re.compile(
    r"\b(?:beard|bearded|chin\s+braid|braided\s+beard|goatee|mustache|facial\s+hair)\b",
    re.IGNORECASE,
)
_STIFF_CLONE_RE = re.compile(
    r"\b(?:standing\s+side[- ]by[- ]side|facing\s+straight\s+forward|a[- ]pose|t[- ]pose|turnaround\s+pose)\b",
    re.IGNORECASE,
)
_STIFF_FORMAL_TRANSLATIONESE_BY_LOCALE: dict[str, re.Pattern[str]] = {
    "de": re.compile(r"\b(?:könnten\s+Sie|würden\s+Sie|haben\s+Sie|sind\s+Sie|Ihnen|Sehr\s+geehrte)\b"),
    "fr": re.compile(r"\b(?:pourriez-vous|veuillez|auriez-vous\s+l'amabilité|je\s+vous\s+prie)\b", re.IGNORECASE),
    "es": re.compile(r"\b(?:usted|ustedes|disculpe|sería\s+tan\s+amable)\b", re.IGNORECASE),
    "zh": re.compile(r"(?:敬請|賜予|閣下|能否請您|請問您)"),
    "ko": re.compile(r"(?:하였습니다|되었습니다|하는\s*상황입니다|말씀드리겠습니다)"),
}


def normalize_locale_code(locale_code: str) -> str:
    """Normalize legacy alias `'ko_reddit'` to canonical flagship code `'ko'`."""
    cleaned = (locale_code or "").strip().lower()
    return "ko" if cleaned == "ko_reddit" else cleaned


def _bubble_effective_len(dialogue: str, locale_code: str) -> int:
    """Measure bubble length with East-Asian visual width awareness for CJK/Hangul scripts."""
    compact = dialogue.replace("\n", "").strip()
    if normalize_locale_code(locale_code) not in ("zh", "ko"):
        return len(compact)
    units = 0.0
    for ch in compact:
        eaw = unicodedata.east_asian_width(ch)
        units += 1.0 if eaw in ("W", "F") else 0.55
    return int(math.ceil(units))


def _is_negated(text: str, start: int) -> bool:
    prefix = text[max(0, start - 44) : start].lower().strip()
    return bool(
        re.search(
            r"(?:\b(?:no|not|never|zero|without|avoid|instead\s+of|strictly\s+zero|kein[e]?|pas\s+de|sin)"
            r"(?:\s+(?:a|an|any|red|plush|3rd|third|middle|ginger|braided|dwarf|or|and|,))*$"
            r"|(?:沒有|不要|無|없는)\s*$)",
            prefix,
        )
    )


def audit_global_script(
    script: EpisodeScript,
    *,
    locale_code: str = "en",
    forbidden_names: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Audit any localized `EpisodeScript` (`en`, `de`, `fr`, `es`, `zh`, `ko`) on core invariants."""
    locale_code = normalize_locale_code(locale_code)
    if locale_code not in CULTURE_PROFILES:
        raise ValueError(f"Unsupported locale_code: {locale_code!r}")
    profile = CULTURE_PROFILES[locale_code]

    errors: list[str] = []
    warnings: list[str] = []

    cuts = list(script.cuts)
    cut_count_ok = 4 <= len(cuts) <= 7
    if not cut_count_ok:
        errors.append(f"Cut count must be 4–7, got {len(cuts)}.")

    wordless_cuts = [c.cut_index for c in cuts if c.wordless]
    wordless_ok = len(wordless_cuts) >= 1
    if not wordless_ok:
        errors.append("Missing mandatory silent close-up cut (`wordless=True`).")

    unique_cast: list[str] = []
    seen_cast: set[str] = set()
    for cut in cuts:
        for raw in cut.characters:
            canon = canonical_cast_name(raw)
            if canon not in seen_cast:
                seen_cast.add(canon)
                unique_cast.append(canon)
    cast_focus_ok = len(unique_cast) <= 4
    if not cast_focus_ok:
        errors.append(f"Cast sprawl: {len(unique_cast)} unique cast members exceeds max 4 ({', '.join(unique_cast)}).")

    cleaned_forbidden = [n.strip() for n in (forbidden_names or ()) if n and len(n.strip()) >= 2]
    anonymity_ok = True
    dialogue_ok = True
    visual_clarity_ok = True
    no_canon_conflict = True

    def _check_anonymity(text: str, where: str, *, check_meta: bool = True) -> None:
        nonlocal anonymity_ok
        if not text:
            return
        low = text.lower()
        for bad in cleaned_forbidden:
            if bad.lower() in low:
                anonymity_ok = False
                errors.append(f"Forbidden name '{bad}' leaked in {where}.")
        if _REDDIT_USER_RE.search(text) or _GUILD_TAG_RE.search(text):
            anonymity_ok = False
            errors.append(f"Player handle or guild tag leaked in {where}: {text!r}.")
        if check_meta and _REDDIT_META_RE.search(text):
            anonymity_ok = False
            errors.append(f"Platform meta-chatter leaked in {where}: {text!r}.")
        if _GLOBAL_FORBIDDEN_KR_GALLERY_RE.search(text):
            anonymity_ok = False
            errors.append(f"Korean gallery reference leaked in {locale_code} {where}.")
        if check_meta and _GLOBAL_FORBIDDEN_HARDCORE_RE.search(text):
            anonymity_ok = False
            errors.append(f"Unreleased Hardcore mode term leaked in {locale_code} {where}: {text!r}.")
        if check_meta and locale_code == "ko" and _KO_GLOBAL_FORBIDDEN_LABEL_RE.search(text):
            anonymity_ok = False
            errors.append(f"Forbidden KR global label ('역수출'/'레딧') leaked in {where}: {text!r}.")

    _check_anonymity(script.source_title, "title", check_meta=True)
    _check_anonymity(script.subtitle, "subtitle", check_meta=True)

    dialogue_cuts = [c for c in cuts if not c.wordless]
    three_line_cuts: list[int] = []
    stiff_cuts: list[int] = []
    has_warlock = "인간 흑마법사" in seen_cast

    for cut in cuts:
        loc = f"cut #{cut.cut_index}"
        dlg = (cut.dialogue or "").strip()
        vp = (cut.visual_prompt or "").strip()

        if not cut.wordless:
            if not cut.speaker:
                warnings.append(f"{loc} is non-wordless but has no speaker.")
            else:
                canon_speaker = canonical_cast_name(cut.speaker)
                canon_chars = [canonical_cast_name(c) for c in cut.characters]
                if canon_speaker not in canon_chars:
                    warnings.append(f"{loc} speaker '{canon_speaker}' is not in cut.characters {canon_chars}.")
            if not dlg:
                dialogue_ok = False
                errors.append(f"{loc} is non-wordless but has empty dialogue.")
            else:
                lines = [ln.strip() for ln in dlg.splitlines() if ln.strip()]
                eff_len = _bubble_effective_len(dlg, locale_code)
                if len(lines) >= 4 or eff_len > profile.max_bubble_chars:
                    dialogue_ok = False
                    errors.append(
                        f"{loc} [{locale_code}] dialogue too long ({len(lines)} lines, {eff_len} > "
                        f"{profile.max_bubble_chars} char budget)."
                    )
                elif len(lines) == 3:
                    three_line_cuts.append(cut.cut_index)

                if _DUAL_SPEAKER_PAREN_RE.search(dlg):
                    dialogue_ok = False
                    errors.append(f"{loc} packs multiple speakers into one bubble.")
                else:
                    speaker_member = resolve_cast_member(cut.speaker) if cut.speaker else None
                    line_labels: list[str] = []
                    prefix_conflict = False
                    for ln in lines:
                        m_ln = _LINE_SPEAKER_PREFIX_RE.match(ln)
                        if not m_ln:
                            continue
                        lbl = m_ln.group(1).strip()
                        line_labels.append(lbl.lower())
                        pref_member = resolve_cast_member(lbl)
                        if (
                            pref_member is not None
                            and speaker_member is not None
                            and pref_member.id != speaker_member.id
                        ):
                            dialogue_ok = False
                            prefix_conflict = True
                            errors.append(
                                f"{loc} speaker prefix '{lbl}:' conflicts with speaker '{cut.speaker}'."
                            )
                            break
                    if not prefix_conflict and len(set(line_labels)) >= 2:
                        dialogue_ok = False
                        errors.append(f"{loc} packs multiple labeled speakers into one bubble.")
                _check_anonymity(dlg, f"{loc} dialogue", check_meta=True)
                formal_re = _STIFF_FORMAL_TRANSLATIONESE_BY_LOCALE.get(locale_code)
                if formal_re:
                    m_formal = formal_re.search(dlg)
                    if m_formal:
                        dialogue_ok = False
                        errors.append(
                            f"{loc} [{locale_code}] dialogue sounds overly formal/translationese "
                            f"({m_formal.group(0)!r}); rewrite in casual native WoW party-chat slang."
                        )

        if cut.item_tooltip:
            tip = cut.item_tooltip
            if locale_code != "ko":
                if tip.wowhead_item_id is not None:
                    no_canon_conflict = False
                    errors.append(
                        f"{loc} [{locale_code}] item_tooltip sets wowhead_item_id={tip.wowhead_item_id}; "
                        "set wowhead_item_id=None on non-KR global editions to prevent Korean Wowhead bleed."
                    )
                if tip.image_path:
                    no_canon_conflict = False
                    errors.append(
                        f"{loc} [{locale_code}] item_tooltip sets screenshot image_path={tip.image_path!r}; "
                        "use localized programmatic text fields instead of Korean screenshots."
                    )
            tip_blob = " ".join(
                [
                    tip.item_name or "",
                    tip.slot_left or "",
                    tip.slot_right or "",
                    *tip.lines,
                    *tip.equip_effects,
                ]
            ).strip()
            if locale_code != "ko" and _HANGUL_RE.search(tip_blob):
                no_canon_conflict = False
                errors.append(f"{loc} [{locale_code}] item_tooltip contains untranslated Korean Hangul text.")
            _check_anonymity(tip_blob, f"{loc} item_tooltip", check_meta=True)

        _check_anonymity(vp, f"{loc} visual_prompt", check_meta=False)

        if len(vp) < 20:
            warnings.append(f"{loc} visual_prompt is very short ({len(vp)} chars); add clear acting/prop detail.")
        m_stiff = _STIFF_CLONE_RE.search(vp)
        if m_stiff and not _is_negated(vp, m_stiff.start()):
            stiff_cuts.append(cut.cut_index)

        if has_warlock:
            for m in _IMP_RE.finditer(f"{dlg} {vp}"):
                if not _is_negated(f"{dlg} {vp}", m.start()):
                    no_canon_conflict = False
                    errors.append(f"{loc} mentions an Imp with Human Warlock (sole companion is Voidwalker).")
                    break

        resolved = [m for m in (resolve_cast_member(c) for c in cut.characters) if m is not None]
        if any(m.id == "dwarf_hunter" for m in resolved):
            for m in _DWARF_BEARD_RE.finditer(vp):
                if not _is_negated(vp, m.start()):
                    no_canon_conflict = False
                    errors.append(f"{loc} requests facial hair on Dwarf Hunter (must stay smooth beardless chin).")
                    break

    if len(dialogue_cuts) >= 3 and len(three_line_cuts) / len(dialogue_cuts) > 0.35:
        dialogue_ok = False
        errors.append(
            f"Too many 3-line bubbles in [{locale_code}]: {len(three_line_cuts)}/{len(dialogue_cuts)} "
            f"(cuts {three_line_cuts})."
        )

    if stiff_cuts:
        msg = f"Stiff standing pose wording in cut(s) {stiff_cuts}; prefer dynamic acting & eye-lines."
        if len(stiff_cuts) >= max(2, len(cuts) // 2):
            visual_clarity_ok = False
            errors.append(msg)
        else:
            warnings.append(msg)

    return {
        "passed": len(errors) == 0,
        "locale": locale_code,
        "errors": errors,
        "warnings": warnings,
        "cut_count": len(cuts),
        "wordless_cuts": wordless_cuts,
        "unique_cast": unique_cast,
        "checks": {
            "cut_count_ok": cut_count_ok,
            "wordless_ok": wordless_ok,
            "cast_focus_ok": cast_focus_ok,
            "anonymity_ok": anonymity_ok,
            "dialogue_ok": dialogue_ok,
            "visual_clarity_ok": visual_clarity_ok,
            "no_canon_conflict": no_canon_conflict,
        },
    }
