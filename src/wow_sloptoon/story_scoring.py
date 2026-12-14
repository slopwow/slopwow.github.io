"""Cross-cultural Universal God-Story scoring taxonomy for global WoW communities.

Evaluates public posts across all 6 target cultural spheres (`en`, `de`, `fr`, `es`, `zh`, `ko`)
for zero-context comic readiness:
- Rewards universal WoW Forever comedy archetypes (loot greed, role friction, fake tanks, world PvP
  karma, class shenanigans, dungeon chaos, wholesome newbie moments) plus narrative turns & engagement.
- Rejects Hardcore-only stories (Hardcore is not released in WoW Forever), balance/patch rants,
  billing/ban/login-error tickets, guild recruiting/trade, dev drama, class-design wishlists, and Q&A.
"""

from __future__ import annotations

import math
import re
from typing import Literal, Sequence
import unicodedata

from pydantic import BaseModel, Field

StoryVerdict = Literal["GOD_STORY", "STRONG", "MAYBE", "SKIP"]


class StoryEvaluation(BaseModel):
    """Cross-cultural comic-readiness score and verdict for a community post."""

    total_score: float
    verdict: StoryVerdict
    universal_themes: list[str] = Field(default_factory=list)
    disqualifiers: list[str] = Field(default_factory=list)
    saturated_topics: list[str] = Field(default_factory=list)
    archive_overlap_episodes: list[str] = Field(default_factory=list)
    breakdown: dict[str, float] = Field(default_factory=dict)


def fold_latin_accents(text: str) -> str:
    """Fold Latin combining diacritics (e.g. 'suscripción' -> 'suscripcion') without decomposing Hangul/CJK."""
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if 0x00C0 <= code <= 0x024F:
            decomposed = unicodedata.normalize("NFKD", ch)
            out.append("".join(c for c in decomposed if unicodedata.category(c) != "Mn"))
        else:
            out.append(ch)
    return "".join(out)


def effective_text_units(text: str) -> int:
    """Count East Asian wide chars as 2 units so CJK/Hangul titles score fairly against Latin titles."""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in (text or "").strip())


def compile_multilingual_terms(terms: Sequence[str], *, raw_patterns: Sequence[str] = ()) -> re.Pattern[str]:
    """Compile ASCII-boundary-safe & accent-folded keyword matcher (works even next to CJK/Hangul chars)."""
    parts: list[str] = list(raw_patterns)
    for raw in terms:
        t = fold_latin_accents(raw)
        esc = re.escape(t)
        if re.fullmatch(r"[A-Za-z0-9 _'-]+", t):
            parts.append(rf"(?<![A-Za-z0-9_]){esc}(?![A-Za-z0-9_])")
        else:
            parts.append(esc)
    return re.compile("|".join(parts), re.IGNORECASE)


UNIVERSAL_ARCHETYPES: tuple[tuple[str, re.Pattern[str], float], ...] = (
    (
        "loot_greed",
        compile_multilingual_terms((
            "ninja", "need roll", "rolled need", "greed", "loot", "chest", "tank tax",
            "bedarf", "gier", "beute", "truhe", "würfel", "würfelt",
            "besoin", "cupi", "butin", "coffre",
            "necesidad", "codicia", "botín", "cofre",
            "黑裝", "需求", "貪婪", "骰子", "寶箱", "搶裝",
            "닌자", "입찰", "차비", "주사위", "먹튀", "주특입",
        )),
        14.0,
    ),
    (
        "role_friction",
        compile_multilingual_terms((
            "tank", "healer", "oom", "wipe", "wiped", "aggro", "pull", "kicked", "kick",
            "heiler", "schutz", "gestorben",
            "soigneur", "heal", "healeur", "exclu",
            "tanque", "sanador", "sin maná", "expulsado",
            "坦克", "補師", "沒魔", "滅團", "引怪", "踢出", "放生",
            "탱커", "힐러", "전멸", "어글", "풀링", "마나", "추방", "전탱", "보기",
        )),
        12.0,
    ),
    (
        "class_shenanigans",
        compile_multilingual_terms((
            "summon", "soul shard", "mage water", "conjured", "portal", "hearthstone",
            "vanish", "feign death", "unending breath", "polymorph", "sheep", "bubble",
            "elevator", "wall skip", "skip", "pet pull", "damage meter", "dps meter",
            "aufzug", "ruhestein", "seelensplitter", "totstellen", "verschwinden",
            "ascenseur", "pierre de foyer", "éclat", "disparition", "feindre la mort",
            "ascensor", "piedra de hogar", "esfumarse", "fingir muerte",
            "電梯", "爐石", "靈魂碎片", "魔息術", "假死", "消失", "麵包水", "傳送門", "跳牆",
            "엘리베이터", "귀환석", "물빵", "소환", "죽척", "칼소멸", "벽점프", "딜미터기", "영원한 숨결",
        )),
        15.0,
    ),
    (
        "forever_pvp_and_spec",
        compile_multilingual_terms((
            "world pvp", "gank", "ganker", "ganked", "camped", "corpse camp", "fake tank", "cat spec",
            "offspec", "off-spec", "battleground", "forever", "skyborne", "alterac", "warsong",
            "pvp", "ehre", "katze", "bär",
            "spé chat", "fakes drood", "drood tank", "serveur pvp", "niveaux en dessous",
            "tryhard", "campo de batalla",
            "野外pvp", "偷襲", "反殺", "假坦", "貓德", "戰場",
            "필드쟁", "선빵", "역관광", "가짜탱", "야드", "전장", "포에버", "스카이본",
        )),
        14.0,
    ),
    (
        "dungeon_chaos",
        compile_multilingual_terms((
            "dungeon", "raid", "pug", "party", "boss", "deadmines", "scarlet monastery",
            "blackrock", "gnomeregan", "undercity", "duskwood", "stitches",
            "instanz", "gruppe", "unterstadt",
            "donjon", "groupe", "fossoyeuse", "profondeurs de rochenoire",
            "mazmorra", "banda", "entrañas",
            "副本", "野團", "幽暗城", "血色", "黑石",
            "던전", "인던", "레이드", "막공", "파티", "언더시티", "붉십", "놈리건",
        )),
        10.0,
    ),
    (
        "newbie_wholesome",
        compile_multilingual_terms((
            "newbie", "noob", "first time", "new player", "sprout", "wholesome", "taught me",
            "anfänger", "neuling", "zum ersten mal",
            "débutant", "nouveau joueur", "première fois",
            "novato", "primera vez", "nuevo jugador",
            "新手", "萌新", "第一次打", "第一次玩",
            "뉴비", "와린이", "와우 처음", "처음인데", "첫 인던", "첫 던전", "초보",
        )),
        10.0,
    ),
    (
        "wow_world_shenanigans",
        compile_multilingual_terms((
            "life tap", "flight path", "fishing", "cooking", "alchemy", "engineering", "blacksmith",
            "mount", "auction", "hillsbrad", "barrens", "stranglethorn", "hyjal", "barrows",
            "maze", "puzzle", "world boss", "duel", "tavern", "guild bank", "corpse run",
            "aderlass", "flugpunkt", "angeln", "reittier", "auktionshaus", "schlingendorntal",
            "connexion", "vol", "pêche", "monture", "hôtel des ventes", "strangleronce",
            "transfusion", "montura", "pesca", "subasta", "vega de tuercespina",
            "燒血", "生命分流", "鳥點", "釣魚", "坐騎", "拍賣", "希爾斯布萊德", "貧瘠之地",
            "荊棘谷", "海山", "迷宮", "跑屍", "世界王", "決鬥", "術士", "牧師", "法師", "德魯伊",
            "생명력 전환", "그리폰", "낚시", "탈것", "경매장", "가시덤불", "불모의 땅", "미궁",
        )),
        13.0,
    ),
)

# Concrete topic families already heavily covered in existing #01-#42 episodes.
# Used ONLY when `existing_archive_digests` is supplied so fresh overseas topics win cleanly.
SATURATED_ARCHIVE_TOPIC_FAMILIES: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = (
    (
        "loot_need_offspec",
        compile_multilingual_terms((
            "need roll", "rolled need", "offspec", "off-spec", "ninja", "lootverteilung",
            "bedarf", "gier", "besoin", "cupi", "necesidad", "codicia", "hunter weapon",
            "全需", "黑裝", "搶裝", "주특입", "부특", "입찰", "닌자",
        )),
        compile_multilingual_terms(("offspec", "needs cloth", "hunter weapon", "hr everything")),
    ),
    (
        "tank_mercenary_tax",
        compile_multilingual_terms((
            "tank tax", "tank service", "tank services", "50g", "30g", "fürs tanken", "furs tanken",
            "gold fürs tanken", "servicios de tanques", "hard reserve", "hard-reserve", "reserved",
            "收費坦", "帶刷收費", "용병 탱커", "탱커 차비", "선입",
        )),
        compile_multilingual_terms(("tank service", "tank tax", "hr everything")),
    ),
    (
        "mage_water_vending",
        compile_multilingual_terms((
            "mage water", "conjured water", "conjure water", "stacks of water", "infinite bread",
            "wasser", "brot", "eau de mage", "agua de mago", "麵包水", "做水", "물빵", "결정수",
        )),
        compile_multilingual_terms(("mage water", "six stacks water", "infinite bread")),
    ),
    (
        "rogue_lockbox_or_kick",
        compile_multilingual_terms((
            "lockbox", "lockpicking", "pick lock", "steal chest", "abrir cofres", "abrir un chest",
            "truhe knacken", "開鎖箱", "금고", "도적 부캐",
        )),
        compile_multilingual_terms(("lockbox", "chest steal", "rogue alt")),
    ),
    (
        "paladin_bubble_macro",
        compile_multilingual_terms((
            "bubble-hearth", "bubble hearth", "divine shield", "cancelaura", "angstblase",
            "bulle-pdf", "pompa", "無敵爐石", "聖盾術", "천보", "보축", "무적귀환",
        )),
        compile_multilingual_terms(("wrong bubble", "bubble cancel")),
    ),
    (
        "dungeon_leaver_fake_dc",
        compile_multilingual_terms((
            "fake dc", "leaver", "dungeonunfähig", "dungeonunfahig", "kinder ins bett",
            "leave mid", "six hours brd", "假斷線", "跳車", "중간 탈주", "애 재웠",
        )),
        compile_multilingual_terms(("fake dc", "six hours brd")),
    ),
    (
        "warlock_summon_taxi",
        compile_multilingual_terms((
            "free summon", "summon taxi", "summon everyone", "porten", "拉人", "공짜 소환", "소환 후",
        )),
        compile_multilingual_terms(("free summons",)),
    ),
    (
        "hunter_pet_or_stable",
        compile_multilingual_terms((
            "stable slot", "stable slots", "lone wolf", "pet pull", "line of sight",
            "establo", "stallplätze", "獸欄", "孤狼", "야수 우리", "고독한 늑대", "펫 보내",
        )),
        compile_multilingual_terms(("stable slots", "lone wolf", "ignores los", "hunter pull")),
    ),
    (
        "tryhard_logs_or_meter",
        compile_multilingual_terms((
            "tryhard", "world buff", "world buffs", "damage meter", "dps meter", "warcraftlogs",
            "parses", "hit 60 first", "빡겜러", "딜 미터기", "풀도핑", "만렙 찍고",
        )),
        compile_multilingual_terms(("tryhard lv35", "damage meter", "hit max level")),
    ),
)

# (name, pattern, weight, mode) — mode="always" triggers in title OR body (never bypassed by extra themes);
# mode="title_or_heavy_body" triggers in title, or in body if <=1 themes OR >=2 distinct term hits.
DISQUALIFIERS: tuple[tuple[str, re.Pattern[str], float, Literal["always", "title_or_heavy_body"]], ...] = (
    (
        "hardcore_unreleased_in_forever",
        compile_multilingual_terms((
            "hardcore", "wowhardcore", "self found", "self-found", "mak'gora", "makgora",
            "we go agane", "go agane", "1-life", "permadeath",
            "專家模式", "專家服", "一命",
            "하드코어", "하코", "캐삭",
        )),
        -45.0,
        "always",
    ),
    (
        "billing_support_ban",
        compile_multilingual_terms(
            (
                "subscription", "billing", "refund", "banned", "ban appeal", "suspended",
                "wow token", "token price", "ficha (en", "ficha de wow", "exploit", "exploits",
                "maintenance", "server down", "ticket", "abonnement", "facturation", "banni", "suspendu",
                "suscripcion", "pago", "baneo", "mantenimiento",
                "伺服器維護", "維護通知", "鎖帳", "封號", "封鎖", "被封鎖", "誤鎖", "儲值", "扣款",
                "異常交易", "金幣交易", "角色名稱",
                "결제", "환불", "영구정지", "정지", "서버점검", "점검", "먹티", "접속불가",
                "접속 불가", "재설치", "방화벽", "오류",
            ),
            raw_patterns=(
                r"(?<![A-Za-z0-9_])blz\d{5,}(?![A-Za-z0-9_])",
                r"(?<![A-Za-z0-9_])ficha\b.*\b\d+k(?![A-Za-z0-9_])",
            ),
        ),
        -35.0,
        "always",
    ),
    (
        "recruitment_trade",
        compile_multilingual_terms((
            "recruiting", "lf guild", "lfm", "looking for guild", "raid team",
            "suche gilde", "gilde sucht", "recrute", "guilde recrute", "busco hermandad",
            "徵人", "招生", "公會招", "團招", "交易區",
            "길드원", "공대원", "모집", "구인", "판매", "구매",
        )),
        -35.0,
        "title_or_heavy_body",
    ),
    (
        "corporate_dev_drama",
        compile_multilingual_terms((
            "holly longdale", "ion hazzikostas", "ion", "microsoft", "activision", "ceo", "stock",
            "layoffs", "blizzard devs", "fire the devs", "devs", "horrible changes",
            "ziqo", "asmongold", "sodapoppin", "xaryu", "savix", "streamer", "實況主", "스트리머",
            "profitable", "closer to retail", "adieu wow", "quitting wow", "unsubscribing",
            "decu par forever", "déçu par forever",
            "go back to retail", "manifesto", "bring back", "died for this", "fix dungeon",
            "please fix", "killed wow", "블리자드 코리아",
        )),
        -28.0,
        "always",
    ),
    (
        "design_wishlist_meta",
        compile_multilingual_terms((
            "should become", "class design", "game design", "rework", "retail dead", "dead game",
            "devrait devenir", "devrait être", "add dungeon/bg finders", "add dungeon finder",
            "dungeon/bg finders", "zeitraubend", "spielspass fur berufstatige",
            "spoilers", "el futuro de", "futuro de wow",
            "future of", "raidlogging", "raidlog", "long-term", "long term", "classic andy",
            "feels misled", "suggestions from", "not classic", "popcorn moment",
            "was soll das blizzard", "was will blizzard", "diskriminierung", "zukunft von",
            "spielerausgleich", "votre bilan", "un constat", "les raids forever sont sorti",
            "diseño de", "diseno de", "propuesta de", "dungeon xp rate", "xp rate",
            "i quit wow", "increased dungeon xp", "disincentivizing group content", "no xp dungeon change",
            "遊戲設計", "營運的建議", "對遊戲設計", "垃圾設計", "設計師",
            "직업 개편", "밸런스 건의", "에 대한 건의", "공격대 출시를 앞두고", "관련 질문",
        )),
        -28.0,
        "always",
    ),
    (
        "balance_patch_rant",
        compile_multilingual_terms(
            (
                "hotfix", "nerf", "nerfs", "nerfed", "buff", "buffs", "patch", "patch notes", "tuning",
                "revert", "balance", "class tuning", "pvp-problem", "cancel wow",
                "raidnerf", "bossnerf", "classnerf", "desequilibre", "desequilibres", "desequilibrio",
                "mise à jour", "actualización", "actualizacion",
                "熱修", "藍帖", "改版", "削弱", "職業調整", "平衡", "調整",
                "패치노트", "패치", "핫픽스", "너프", "버프", "밸런스", "상향", "하향",
                "équilibre", "équilibrage", "equilibrio", "parche", "anpassung",
            ),
            raw_patterns=(
                r"(?<![A-Za-z0-9_])(?:raid|boss|class|pvp|spell|dungeon)nerfs?(?![A-Za-z0-9_])",
            ),
        ),
        -28.0,
        "title_or_heavy_body",
    ),
    (
        "language_barrier_regional",
        compile_multilingual_terms((
            "language barrier", "speak english", "english only", "non-english",
            "french server", "german server", "spanish server", "spanish realm",
            "barriere de la langue", "parler anglais", "serveur fr", "serveur francais",
            "serveur anglais", "sprachbarriere", "englisch sprechen", "deutscher server",
            "deutschen server", "nur englisch", "barrera del idioma", "barrera linguistica",
            "hablar ingles", "servidor espanol", "servidor ingles",
            "語言障礙", "語言不通", "不會英文", "全英文",
            "언어 장벽", "언어장벽", "영알못", "영어 못해",
            "wordplay", "pun only", "untranslatable", "말장난", "언어유희",
        )),
        -32.0,
        "always",
    ),
    (
        "tech_glitch_report",
        compile_multilingual_terms(
            (
                "bug", "bugs", "lag", "fps", "crash", "disconnect", "latency", "high ping",
                "delayed looting", "斷線", "튕김",
            ),
            raw_patterns=(
                r"(?<![A-Za-z0-9_])\d{3,4}(?:,\d{3})?\s*ms(?![A-Za-z0-9_])",
            ),
        ),
        -26.0,
        "title_or_heavy_body",
    ),
    (
        "addon_tech_help",
        compile_multilingual_terms((
            "weakauras", "weakaura", "addon", "macro help", "keybind", "elvui",
            "애드온", "매크로", "위크오라", "견적", "질문드립니다", "插件", "巨集",
        )),
        -22.0,
        "title_or_heavy_body",
    ),
)

TURN_AND_DIALOGUE_RE = re.compile(
    r'["“”「」『』]|'
    r"\b(?:turns out|until|suddenly|meanwhile|plot twist|instead|literally|haha|lmao|lol|"
    r"plötzlich|stellt sich heraus|soudain|finalement|mdr|de repente|resulta que|jaja)\b|"
    r"(?:結果|竟然|沒想到|笑死|居然|갑자기|알고 보니|결국|실화|레전드|ㅋㅋ|ㅎㅎ)",
    re.IGNORECASE,
)


def detect_archive_topic_overlap(
    *,
    title: str,
    body: str = "",
    existing_archive_digests: Sequence[tuple[str, str]] | None = None,
) -> tuple[list[str], list[str]]:
    """Detect whether a candidate repeats a topic family already covered in the existing archive."""
    if not existing_archive_digests:
        return [], []
    folded_post = fold_latin_accents(f"{title or ''}\n{(body or '')[:800]}")
    norm_entries = [
        (ep, fold_latin_accents(re.sub(r"[_:]+", " ", f"{ep} {digest}")))
        for ep, digest in existing_archive_digests
    ]
    archive_blob = "\n".join(text for _, text in norm_entries)

    saturated: list[str] = []
    matched_eps: list[str] = []
    seen_eps: set[str] = set()
    for family_name, post_pattern, archive_pattern in SATURATED_ARCHIVE_TOPIC_FAMILIES:
        if not archive_pattern.search(archive_blob):
            continue
        title_hit = bool(post_pattern.search(fold_latin_accents(title or "")))
        body_hits = len({m.group(0).lower() for m in post_pattern.finditer(folded_post)})
        if title_hit or body_hits >= 2:
            saturated.append(family_name)
            for ep_label, norm_text in norm_entries:
                if ep_label not in seen_eps and archive_pattern.search(norm_text):
                    seen_eps.add(ep_label)
                    matched_eps.append(ep_label)
                    if len(matched_eps) >= 4:
                        break
    return saturated, matched_eps


def score_universal_story(
    *,
    title: str,
    body: str = "",
    comments: Sequence[str] = (),
    likes: int = 0,
    comments_count: int = 0,
    community: str = "",
    url: str = "",
    existing_archive_digests: Sequence[tuple[str, str]] | None = None,
) -> StoryEvaluation:
    """Score a community post for cross-cultural Universal God-Story comic suitability."""
    clean_title = (title or "").strip()
    clean_body = (body or "").strip()
    folded_title = fold_latin_accents(clean_title)
    folded_body = fold_latin_accents(clean_body)
    folded_meta = fold_latin_accents(f"{community or ''} {url or ''}".strip())
    combined = f"{folded_title}\n{folded_body}"

    archetype_score = 0.0
    matched_themes: list[str] = []
    for theme_name, pattern, weight in UNIVERSAL_ARCHETYPES:
        hits = len({m.group(0).lower() for m in pattern.finditer(combined)})
        if hits > 0:
            matched_themes.append(theme_name)
            archetype_score += weight + min((hits - 1) * 3.0, 6.0)
    archetype_score = min(archetype_score, 48.0)

    penalty = 0.0
    disqualifiers: list[str] = []
    hard_disq_set: set[str] = set()
    for disq_name, pattern, weight, mode in DISQUALIFIERS:
        in_title = bool(pattern.search(folded_title)) or (
            mode == "always" and bool(folded_meta) and bool(pattern.search(folded_meta))
        )
        body_hits = len({m.group(0).lower() for m in pattern.finditer(folded_body)}) if folded_body else 0
        if in_title:
            disqualifiers.append(disq_name)
            hard_disq_set.add(disq_name)
            penalty += weight
        elif body_hits > 0 and (mode == "always" or len(matched_themes) <= 1 or body_hits >= 2):
            disqualifiers.append(disq_name)
            penalty += weight if mode == "always" else weight * 0.7
            if mode == "always" or (disq_name in {"balance_patch_rant", "recruitment_trade"} and body_hits >= 2):
                hard_disq_set.add(disq_name)

    saturated_topics, overlap_eps = detect_archive_topic_overlap(
        title=clean_title,
        body=clean_body,
        existing_archive_digests=existing_archive_digests,
    )
    saturation_penalty = -min(len(saturated_topics) * 18.0, 30.0) if saturated_topics else 0.0

    clarity = 0.0
    body_len = len(clean_body)
    if 80 <= body_len <= 2200:
        clarity += 18.0
    elif 35 <= body_len < 80:
        clarity += 8.0
    elif 2200 < body_len <= 4500:
        clarity += 9.0
    elif body_len == 0:
        if effective_text_units(clean_title) < 24:
            clarity -= 10.0
            disqualifiers.append("title_only_stub")
        else:
            clarity += 2.0
    else:
        clarity -= 4.0

    turn_hits = len(list(TURN_AND_DIALOGUE_RE.finditer(combined)))
    clarity += min(turn_hits * 3.5, 14.0)
    if "?" in clean_title or "!" in clean_title:
        clarity += 2.5
    if comments:
        clarity += min(len(comments) * 1.2, 6.0)
    if likes == 0 and comments_count == 0 and len(matched_themes) <= 1 and turn_hits == 0:
        clarity -= 6.0

    engagement = 0.0
    if likes > 0:
        engagement += min(math.log1p(likes) * 4.0, 18.0)
    if comments_count > 0:
        engagement += min(math.log1p(comments_count) * 3.0, 12.0)

    total = round(archetype_score + clarity + engagement + penalty + saturation_penalty, 2)

    if hard_disq_set or not matched_themes or total < 24.0:
        verdict: StoryVerdict = "SKIP"
    elif saturated_topics:
        verdict = "MAYBE"
    elif total >= 58.0 and len(matched_themes) >= 2 and not disqualifiers:
        verdict = "GOD_STORY"
    elif total >= 38.0 and matched_themes and not disqualifiers:
        verdict = "STRONG"
    else:
        verdict = "MAYBE"

    return StoryEvaluation(
        total_score=total,
        verdict=verdict,
        universal_themes=matched_themes,
        disqualifiers=disqualifiers,
        saturated_topics=saturated_topics,
        archive_overlap_episodes=overlap_eps,
        breakdown={
            "archetype": round(archetype_score, 2),
            "clarity": round(clarity, 2),
            "engagement": round(engagement, 2),
            "penalty": round(penalty, 2),
            "saturation": round(saturation_penalty, 2),
        },
    )
