"""Multi-culture WoW community scout and cross-cultural Universal God-Story evaluator.

Discovers public WoW stories across all 6 target cultural spheres (`en`, `de`, `fr`, `es`, `zh`, `ko`):
- Blizzard Official Regional Discourse Forums (`US`, `EU-EN`, `EU-DE`, `EU-FR`, `EU-ES`, `LATAM-ES`, `TW-ZH`, `KR`)
- Taiwan PTT WOW board (`ptt.cc/bbs/WOW`)
- Reddit JSON / Atom feeds (`r/classicwow`, `r/wow`) + offline snapshot JSON loading (WoW Forever / Classic+ only; Hardcore excluded)
- DCInside `wowforever` adapter (`from_gallery_post`)

Policy note:
- Strictly public HTTP GET requests only.
- Never attempts to bypass CAPTCHAs, rate limits, or anti-bot gates: HTTP 403/429/503 or
  CAPTCHA challenges immediately raise `CommunityAccessBlockedError` and are skipped cleanly
  during multi-region scans.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from pathlib import Path
from typing import Any, Literal, Mapping, Sequence
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
import httpx
from pydantic import BaseModel, ConfigDict, Field

from wow_sloptoon.models import GalleryPost
from wow_sloptoon.story_scoring import (
    StoryEvaluation,
    StoryVerdict,
    score_universal_story,
)


SourceKind = Literal["discourse", "reddit_json", "reddit_atom", "ptt_html"]

DEFAULT_GLOBAL_HEADERS: dict[str, str] = {
    "User-Agent": "Mozilla/5.0 (compatible; SlopWowToonScout/1.0; +https://slopwow.github.io)",
    "Accept": "application/json, application/atom+xml, text/html;q=0.9, */*;q=0.8",
}

_BLOCKED_MARKERS: tuple[str, ...] = (
    "captcha",
    "recaptcha",
    "hcaptcha",
    "cf-turnstile",
    "verify you are human",
    "whoa there, pardner",
    "over18-notice",
    "已年滿十八歲",
    "/ask/over18",
)


class CommunityAccessBlockedError(RuntimeError):
    """Raised when a community endpoint returns HTTP 403/429/503 or an anti-bot gate."""


@dataclass(frozen=True)
class CommunitySource:
    """Descriptor for one public regional WoW community feed."""

    id: str
    community: str
    culture_code: str
    source_lang: str
    kind: SourceKind
    list_url: str
    base_url: str
    default_enabled: bool = True


GLOBAL_COMMUNITY_SOURCES: tuple[CommunitySource, ...] = (
    CommunitySource(
        id="blizz_us_en",
        community="Blizzard US-EN Forums",
        culture_code="en",
        source_lang="en",
        kind="discourse",
        list_url="https://us.forums.blizzard.com/en/wow/top.json?period=monthly",
        base_url="https://us.forums.blizzard.com/en/wow",
    ),
    CommunitySource(
        id="blizz_eu_en",
        community="Blizzard EU-EN Forums",
        culture_code="en",
        source_lang="en",
        kind="discourse",
        list_url="https://eu.forums.blizzard.com/en/wow/top.json?period=monthly",
        base_url="https://eu.forums.blizzard.com/en/wow",
    ),
    CommunitySource(
        id="blizz_eu_de",
        community="Blizzard EU-DE Forums",
        culture_code="de",
        source_lang="de",
        kind="discourse",
        list_url="https://eu.forums.blizzard.com/de/wow/top.json?period=monthly",
        base_url="https://eu.forums.blizzard.com/de/wow",
    ),
    CommunitySource(
        id="blizz_eu_fr",
        community="Blizzard EU-FR Forums",
        culture_code="fr",
        source_lang="fr",
        kind="discourse",
        list_url="https://eu.forums.blizzard.com/fr/wow/top.json?period=monthly",
        base_url="https://eu.forums.blizzard.com/fr/wow",
    ),
    CommunitySource(
        id="blizz_eu_es",
        community="Blizzard EU-ES Forums",
        culture_code="es",
        source_lang="es",
        kind="discourse",
        list_url="https://eu.forums.blizzard.com/es/wow/top.json?period=monthly",
        base_url="https://eu.forums.blizzard.com/es/wow",
    ),
    CommunitySource(
        id="blizz_latam_es",
        community="Blizzard LATAM-ES Forums",
        culture_code="es",
        source_lang="es",
        kind="discourse",
        list_url="https://us.forums.blizzard.com/es/wow/top.json?period=monthly",
        base_url="https://us.forums.blizzard.com/es/wow",
    ),
    CommunitySource(
        id="blizz_tw_zh",
        community="Blizzard TW-ZH Forums",
        culture_code="zh",
        source_lang="zh",
        kind="discourse",
        list_url="https://tw.forums.blizzard.com/zh/wow/top.json?period=monthly",
        base_url="https://tw.forums.blizzard.com/zh/wow",
    ),
    CommunitySource(
        id="ptt_wow_zh",
        community="PTT WOW",
        culture_code="zh",
        source_lang="zh",
        kind="ptt_html",
        list_url="https://www.ptt.cc/bbs/WOW/index.html",
        base_url="https://www.ptt.cc",
    ),
    CommunitySource(
        id="blizz_kr_ko",
        community="Blizzard KR Forums",
        culture_code="ko",
        source_lang="ko",
        kind="discourse",
        list_url="https://kr.forums.blizzard.com/ko/wow/top.json?period=monthly",
        base_url="https://kr.forums.blizzard.com/ko/wow",
        default_enabled=False,
    ),
    CommunitySource(
        id="reddit_classicwow",
        community="r/classicwow",
        culture_code="en",
        source_lang="en",
        kind="reddit_json",
        list_url="https://www.reddit.com/r/classicwow/top.json?t=week&limit=25",
        base_url="https://www.reddit.com",
    ),
    CommunitySource(
        id="reddit_wow",
        community="r/wow",
        culture_code="en",
        source_lang="en",
        kind="reddit_json",
        list_url="https://www.reddit.com/r/wow/top.json?t=week&limit=25",
        base_url="https://www.reddit.com",
        default_enabled=False,
    ),
)

SOURCE_BY_ID: dict[str, CommunitySource] = {s.id: s for s in GLOBAL_COMMUNITY_SOURCES}

_SHORT_FORUM_PREFIX_MAP: dict[str, str] = {
    "us_en": "blizz_us_en",
    "eu_en": "blizz_eu_en",
    "eu_de": "blizz_eu_de",
    "eu_fr": "blizz_eu_fr",
    "eu_es": "blizz_eu_es",
    "latam_es": "blizz_latam_es",
    "tw_zh": "blizz_tw_zh",
    "kr_ko": "blizz_kr_ko",
    "de": "blizz_eu_de",
    "fr": "blizz_eu_fr",
    "es": "blizz_eu_es",
}


def expand_global_source_id_aliases(raw_id: str) -> set[str]:
    """Normalize any historical or canonical source ID into all matching dedup keys.

    Ensures `blizz_eu_de:340748`, `eu_de_340748`, and `de340748` all match each other.
    """
    val = (raw_id or "").strip()
    if not val:
        return set()
    low = val.lower()
    aliases: set[str] = {val, low}

    # Canonical `<source_id>:<item_id>` -> also emit legacy `<short>_<item_id>` & `<lang><item_id>`
    if ":" in low:
        src, item = low.split(":", 1)
        item = item.strip()
        if item:
            aliases.add(f"{src}:{item}")
            if src.startswith("blizz_"):
                short = src[len("blizz_") :]
                aliases.add(f"{short}_{item}")
                if "_" in short:
                    lang = short.split("_", 1)[1]
                    aliases.add(f"{lang}{item}")
            elif src == "ptt_wow_zh":
                aliases.add(f"ptt_{item}")
                aliases.add(item)
            elif src.startswith("reddit_"):
                aliases.add(f"reddit_{item}")
    else:
        # Legacy `eu_de_340748` or `ptt_M.123...` or `fr135960` -> emit canonical `blizz_*:<id>`
        m_under = re.match(r"^(us_en|eu_en|eu_de|eu_fr|eu_es|latam_es|tw_zh|kr_ko)_(\d+)$", low)
        if m_under:
            prefix, tid = m_under.group(1), m_under.group(2)
            canon = _SHORT_FORUM_PREFIX_MAP[prefix]
            aliases.add(f"{canon}:{tid}")
            aliases.add(f"{prefix.split('_', 1)[1]}{tid}")
        m_compact = re.match(r"^(de|fr|es)(\d{4,})$", low)
        if m_compact:
            lang, tid = m_compact.group(1), m_compact.group(2)
            canon = _SHORT_FORUM_PREFIX_MAP[lang]
            aliases.add(f"{canon}:{tid}")
            aliases.add(f"eu_{lang}_{tid}")
        m_ptt = re.match(r"^(?:ptt_wow_zh[_:]|ptt_)(m\.\d+\.a\.[a-z0-9]+)$", low)
        if m_ptt:
            pid = m_ptt.group(1)
            aliases.add(f"ptt_wow_zh:{pid}")
            aliases.add(pid)
    return aliases


def source_id_is_already_produced(source_id: str, existing_source_ids: set[str]) -> bool:
    """Return True if any canonical alias of `source_id` already exists in `existing_source_ids`."""
    if not existing_source_ids:
        return False
    if source_id in existing_source_ids:
        return True
    cand_aliases = expand_global_source_id_aliases(source_id)
    if cand_aliases & existing_source_ids:
        return True
    # Also check lowercase normalized forms when caller passed raw unexpanded IDs
    low_existing = {x.lower() for x in existing_source_ids}
    if cand_aliases & low_existing:
        return True
    return False


class GlobalCommunityPost(BaseModel):
    """Normalized public WoW community post across Reddit, Discourse forums, PTT, and DCInside."""

    model_config = ConfigDict(extra="ignore")

    source_id: str = Field(..., description="Unique prefixed ID such as 'blizz_eu_de:340262' or 'reddit_classicwow:abc123'.")
    community: str = Field(..., description="Human-readable community label.")
    culture_code: str = Field(..., description="Target edition locale key (`en`, `de`, `fr`, `es`, `zh`, `ko`).")
    source_lang: str = Field(..., description="Original language code (`en`, `de`, `fr`, `es`, `zh`, `ko`).")
    title: str = Field(..., description="Post title.")
    url: str = Field(default="", description="Public post URL.")
    body: str = Field(default="", description="Cleaned plain-text post body.")
    comments: list[str] = Field(default_factory=list, description="Selected cleaned top replies.")
    likes: int = Field(default=0, ge=0)
    comments_count: int = Field(default=0, ge=0)
    views: int = Field(default=0, ge=0)
    has_media: bool = Field(default=False)
    created_at: str = Field(default="")


class ScoutCandidate(BaseModel):
    """Ranked pair of a normalized community post and its story evaluation."""

    post: GlobalCommunityPost
    evaluation: StoryEvaluation


class GlobalScoutReport(BaseModel):
    """Aggregated result of a multi-region public WoW community scout run."""

    candidates: list[ScoutCandidate] = Field(default_factory=list)
    scanned_sources: list[str] = Field(default_factory=list)
    blocked_sources: dict[str, str] = Field(default_factory=dict)
    failed_sources: dict[str, str] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Cleaning & Public Response Parsers
# ---------------------------------------------------------------------------

def _clean_text(text: str) -> str:
    text = (text or "").replace("\xa0", " ").replace("\r\n", "\n")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    out: list[str] = []
    blanks = 0
    for ln in lines:
        if not ln:
            blanks += 1
            if blanks <= 1 and out:
                out.append("")
        else:
            blanks = 0
            out.append(ln)
    return "\n".join(out).strip()


def _html_to_clean_text(raw_html: str) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    for junk in soup.select("script, style, blockquote.quote"):
        junk.decompose()
    return _clean_text(soup.get_text("\n", strip=True))


def _check_response_not_blocked(text: str, status_code: int) -> None:
    if status_code in (403, 429, 503):
        raise CommunityAccessBlockedError(f"HTTP {status_code} (skipped without bypass)")
    low = (text or "").lower()
    if any(m in low for m in _BLOCKED_MARKERS) and "topic_list" not in low and '"children"' not in low:
        raise CommunityAccessBlockedError("Anti-bot / CAPTCHA gate detected (skipped without bypass)")


def _is_official_discourse_user(user: Mapping[str, Any]) -> bool:
    """Return True if a Discourse user entry represents Blizzard staff, moderators, or official bots."""
    if user.get("admin") or user.get("moderator"):
        return True
    uname = str(user.get("username") or "").strip().lower()
    if uname in {"blizzardentertainment", "system"}:
        return True
    group = str(user.get("primary_group_name") or "").strip().lower()
    return group.startswith(("api_users", "blizzard", "cs-", "community-manager"))


def parse_discourse_topic_list(
    payload: Mapping[str, Any],
    source: CommunitySource,
) -> list[GlobalCommunityPost]:
    """Parse Blizzard Discourse `/top.json` or `/latest.json` topic listings (excluding official staff posts)."""
    users_list = payload.get("users") or []
    staff_user_ids: set[int] = {
        int(u["id"])
        for u in users_list
        if isinstance(u, dict) and u.get("id") is not None and _is_official_discourse_user(u)
    }

    topics = (payload.get("topic_list") or {}).get("topics") or []
    posts: list[GlobalCommunityPost] = []
    seen: set[int] = set()
    for t in topics:
        if not isinstance(t, dict):
            continue
        if t.get("pinned") or t.get("pinned_globally") or t.get("archived"):
            continue
        posters = t.get("posters") or []
        if posters and isinstance(posters[0], dict):
            op_uid = posters[0].get("user_id")
            if op_uid is not None and int(op_uid) in staff_user_ids:
                continue
        tid = t.get("id")
        if tid is None or tid in seen:
            continue
        title = _clean_text(str(t.get("title") or ""))
        if not title:
            continue
        seen.add(int(tid))
        slug = str(t.get("slug") or "topic").strip()
        url = f"{source.base_url.rstrip('/')}/t/{slug}/{tid}"
        posts.append(
            GlobalCommunityPost(
                source_id=f"{source.id}:{tid}",
                community=source.community,
                culture_code=source.culture_code,
                source_lang=source.source_lang,
                title=title,
                url=url,
                body=_clean_text(str(t.get("excerpt") or "")),
                likes=max(0, int(t.get("like_count") or 0)),
                comments_count=max(0, int(t.get("reply_count") or max(0, int(t.get("posts_count") or 1) - 1))),
                views=max(0, int(t.get("views") or 0)),
                created_at=str(t.get("created_at") or ""),
            )
        )
    return posts


def parse_discourse_topic_detail(
    payload: Mapping[str, Any],
    base_post: GlobalCommunityPost,
    *,
    max_comments: int = 8,
) -> GlobalCommunityPost:
    """Enrich a Discourse `GlobalCommunityPost` with OP body and top replies from `/t/<id>.json`."""
    stream = (payload.get("post_stream") or {}).get("posts") or []
    body = base_post.body
    comments: list[str] = []
    for idx, item in enumerate(stream):
        if not isinstance(item, dict):
            continue
        cleaned = _html_to_clean_text(str(item.get("cooked") or ""))
        if not cleaned:
            continue
        if idx == 0:
            body = cleaned
        elif len(comments) < max_comments and cleaned not in comments:
            comments.append(cleaned[:280])
    title = _clean_text(str(payload.get("title") or base_post.title)) or base_post.title
    return base_post.model_copy(
        update={
            "title": title,
            "body": body,
            "comments": comments or list(base_post.comments),
        }
    )


def parse_reddit_listing(
    payload: Mapping[str, Any],
    source: CommunitySource,
) -> list[GlobalCommunityPost]:
    """Parse a public Reddit listing JSON payload (`top.json` / `hot.json` / saved export)."""
    children = (payload.get("data") or {}).get("children") or []
    posts: list[GlobalCommunityPost] = []
    seen: set[str] = set()
    for child in children:
        data = child.get("data") if isinstance(child, dict) else None
        if not isinstance(data, dict) or data.get("stickied"):
            continue
        rid = str(data.get("id") or "").strip()
        title = _clean_text(str(data.get("title") or ""))
        if not rid or not title or rid in seen:
            continue
        seen.add(rid)
        permalink = str(data.get("permalink") or "")
        url = urljoin(source.base_url, permalink) if permalink else str(data.get("url") or "")
        body = _clean_text(str(data.get("selftext") or ""))
        has_media = bool(data.get("is_video") or data.get("post_hint") in {"image", "hosted:video", "rich:video"})
        posts.append(
            GlobalCommunityPost(
                source_id=f"{source.id}:{rid}",
                community=source.community,
                culture_code=source.culture_code,
                source_lang=source.source_lang,
                title=title,
                url=url,
                body=body,
                likes=max(0, int(data.get("ups") or data.get("score") or 0)),
                comments_count=max(0, int(data.get("num_comments") or 0)),
                has_media=has_media,
                created_at=str(data.get("created_utc") or ""),
            )
        )
    return posts


def parse_reddit_atom(xml_text: str, source: CommunitySource) -> list[GlobalCommunityPost]:
    """Parse a public Reddit Atom RSS XML feed safely into `GlobalCommunityPost` entries."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid Atom XML from {source.id}: {exc}") from exc

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    posts: list[GlobalCommunityPost] = []
    for entry in root.findall("atom:entry", ns):
        eid = _clean_text(entry.findtext("atom:id", default="", namespaces=ns))
        title = _clean_text(entry.findtext("atom:title", default="", namespaces=ns))
        if not title:
            continue
        link_el = entry.find("atom:link", ns)
        url = str(link_el.attrib.get("href", "")) if link_el is not None else ""
        content_raw = entry.findtext("atom:content", default="", namespaces=ns)
        body = _html_to_clean_text(content_raw)
        slug_id = re.sub(r"[^A-Za-z0-9_-]+", "", eid.split("_")[-1]) or str(len(posts) + 1)
        posts.append(
            GlobalCommunityPost(
                source_id=f"{source.id}:{slug_id}",
                community=source.community,
                culture_code=source.culture_code,
                source_lang=source.source_lang,
                title=title,
                url=url,
                body=body,
                created_at=_clean_text(entry.findtext("atom:updated", default="", namespaces=ns)),
            )
        )
    return posts


_PTT_SKIP_PREFIXES: tuple[str, ...] = (
    "[公告]", "[徵人]", "[交易]", "[買賣]", "[情報]", "[發錢]", "[＄＄]", "[實況]",
)
_PTT_REPLY_PREFIX_RE = re.compile(r"^(?:(?:Re|Fw)\s*:\s*)+", re.IGNORECASE)


def parse_ptt_board_list(html_text: str, source: CommunitySource) -> list[GlobalCommunityPost]:
    """Parse Taiwan PTT WOW board listing HTML (`ptt.cc/bbs/WOW/index.html`)."""
    soup = BeautifulSoup(html_text, "html.parser")
    posts: list[GlobalCommunityPost] = []
    seen: set[str] = set()
    for row in soup.select("div.r-ent"):
        anchor = row.select_one("div.title a")
        if anchor is None or not anchor.get("href"):
            continue
        title = _clean_text(anchor.get_text(" ", strip=True))
        base_title = _PTT_REPLY_PREFIX_RE.sub("", title).strip()
        if not title or any(base_title.startswith(p) for p in _PTT_SKIP_PREFIXES):
            continue
        href = str(anchor["href"]).strip()
        pid = Path(href).stem
        if not pid or pid in seen:
            continue
        seen.add(pid)
        nrec_el = row.select_one("div.nrec")
        nrec_txt = nrec_el.get_text(strip=True) if nrec_el else ""
        if nrec_txt == "爆":
            likes = 100
        elif nrec_txt.isdigit():
            likes = int(nrec_txt)
        else:
            likes = 0
        posts.append(
            GlobalCommunityPost(
                source_id=f"{source.id}:{pid}",
                community=source.community,
                culture_code=source.culture_code,
                source_lang=source.source_lang,
                title=title,
                url=urljoin(source.base_url, href),
                likes=likes,
            )
        )
    return posts


def parse_ptt_post_detail(
    html_text: str,
    base_post: GlobalCommunityPost,
    *,
    max_comments: int = 8,
) -> GlobalCommunityPost:
    """Extract clean article body and push comments from a PTT WOW post HTML page."""
    soup = BeautifulSoup(html_text, "html.parser")
    main = soup.select_one("#main-content")
    if main is None:
        return base_post

    comments: list[str] = []
    for push in main.select("div.push"):
        content_el = push.select_one("span.push-content")
        if content_el:
            raw_push = re.sub(r"^:\s*", "", content_el.get_text(" ", strip=True))
            txt = _clean_text(raw_push)
            if txt and len(comments) < max_comments and txt not in comments:
                comments.append(txt[:240])
        push.decompose()

    for meta in main.select("div.article-metaline, div.article-metaline-right, span.f2"):
        meta.decompose()
    raw_body = _clean_text(main.get_text("\n", strip=True))
    # Trim standard PTT `--` signature block even when `--` sits at EOF after `span.f2` removal
    raw_body = re.split(r"(?:\n|^)--(?:\n|$)", raw_body, maxsplit=1)[0].strip()

    return base_post.model_copy(
        update={
            "body": raw_body,
            "comments": comments or list(base_post.comments),
            "comments_count": max(base_post.comments_count, len(comments)),
        }
    )


def from_gallery_post(post: GalleryPost, *, culture_code: str = "ko") -> GlobalCommunityPost:
    """Adapt an existing DCInside `GalleryPost` into the unified `GlobalCommunityPost` model."""
    return GlobalCommunityPost(
        source_id=f"dc_wowforever:{post.post_no}",
        community="DCInside wowforever",
        culture_code=culture_code,
        source_lang="ko",
        title=post.title,
        url=post.url,
        body=post.body,
        comments=list(post.comments),
        likes=post.recommends,
        comments_count=post.comments_count,
        views=post.views,
        created_at=post.date_str,
    )


def _reddit_export_source(listing_payload: Mapping[str, Any]) -> CommunitySource:
    sub = "reddit_export"
    children = (listing_payload.get("data") or {}).get("children") or []
    first = children[0] if children else {}
    if isinstance(first, dict) and isinstance(first.get("data"), dict):
        sub_name = str(first["data"].get("subreddit") or "").strip()
        if sub_name:
            sub = f"r/{sub_name}"
    return CommunitySource(
        id=f"json_{re.sub(r'[^a-z0-9]+', '_', sub.lower()).strip('_')}",
        community=sub,
        culture_code="en",
        source_lang="en",
        kind="reddit_json",
        list_url="",
        base_url="https://www.reddit.com",
    )


def _is_reddit_listing_dict(obj: Any) -> bool:
    return isinstance(obj, dict) and isinstance(obj.get("data"), dict) and isinstance(obj["data"].get("children"), list)


def load_posts_from_json(path: Path) -> list[GlobalCommunityPost]:
    """Load offline/exported community posts (list, `{'posts': [...]}`, Reddit listing, or Reddit thread `[post, comments]`)."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if _is_reddit_listing_dict(payload):
        return parse_reddit_listing(payload, _reddit_export_source(payload))

    # Browser-exported single Reddit thread (`/comments/<id>.json` -> `[post_listing, comments_listing]`)
    if isinstance(payload, list) and payload and _is_reddit_listing_dict(payload[0]):
        posts = parse_reddit_listing(payload[0], _reddit_export_source(payload[0]))
        if posts and len(payload) >= 2 and _is_reddit_listing_dict(payload[1]):
            comments: list[str] = []
            for child in (payload[1].get("data") or {}).get("children") or []:
                cdata = child.get("data") if isinstance(child, dict) else None
                if not isinstance(cdata, dict) or cdata.get("stickied"):
                    continue
                cbody = _clean_text(str(cdata.get("body") or ""))
                if cbody and cbody not in {"[deleted]", "[removed]"} and cbody not in comments:
                    comments.append(cbody[:280])
                    if len(comments) >= 8:
                        break
            if comments:
                posts[0] = posts[0].model_copy(update={"comments": comments})
        return posts

    items = payload.get("posts", []) if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise ValueError(f"Unsupported JSON root in {path}: expected list, Reddit listing, or {{'posts': [...]}}.")
    return [GlobalCommunityPost.model_validate(item) for item in items]


# ---------------------------------------------------------------------------
# Cross-Cultural Universal God-Story Evaluator (delegated to `story_scoring.py`)
# ---------------------------------------------------------------------------

def evaluate_universal_story(
    post: GlobalCommunityPost,
    *,
    existing_archive_digests: Sequence[tuple[str, str]] | None = None,
) -> StoryEvaluation:
    """Score a post for cross-cultural Universal God-Story comic suitability (zero-context readability)."""
    return score_universal_story(
        title=post.title,
        body=post.body,
        comments=post.comments,
        likes=post.likes,
        comments_count=post.comments_count,
        community=post.community,
        url=post.url,
        existing_archive_digests=existing_archive_digests,
    )


def rank_global_stories(
    posts: Sequence[GlobalCommunityPost],
    *,
    existing_source_ids: set[str] | None = None,
    existing_archive_digests: Sequence[tuple[str, str]] | None = None,
    include_skipped: bool = False,
    fresh_only: bool = False,
) -> list[ScoutCandidate]:
    """Deduplicate, evaluate, and rank global WoW community stories best-first."""
    skip_ids: set[str] = set()
    for raw in existing_source_ids or set():
        skip_ids.update(expand_global_source_id_aliases(raw))
    seen: set[str] = set()
    ranked: list[ScoutCandidate] = []
    for post in posts:
        if source_id_is_already_produced(post.source_id, skip_ids) or post.source_id in seen:
            continue
        seen.add(post.source_id)
        ev = evaluate_universal_story(post, existing_archive_digests=existing_archive_digests)
        if not include_skipped and ev.verdict == "SKIP":
            continue
        if fresh_only and ev.saturated_topics:
            continue
        ranked.append(ScoutCandidate(post=post, evaluation=ev))
    ranked.sort(
        key=lambda c: (
            not bool(c.evaluation.saturated_topics),
            c.evaluation.total_score,
            len(c.evaluation.universal_themes),
            c.post.likes,
        ),
        reverse=True,
    )
    return ranked


# ---------------------------------------------------------------------------
# Multi-Culture Public HTTP Scout
# ---------------------------------------------------------------------------

class GlobalCommunityScout:
    """Public read-only multi-region WoW community scout with graceful block isolation."""

    def __init__(
        self,
        *,
        timeout: float = 12.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.timeout = timeout
        self._external_client = client

    def _get(self, url: str, *, client: httpx.Client | None = None) -> httpx.Response:
        active = client or self._external_client
        if active is not None:
            resp = active.get(url, headers=DEFAULT_GLOBAL_HEADERS)
            _check_response_not_blocked(resp.text, resp.status_code)
            resp.raise_for_status()
            return resp
        with httpx.Client(timeout=self.timeout, follow_redirects=True, headers=DEFAULT_GLOBAL_HEADERS) as c:
            resp = c.get(url)
            _check_response_not_blocked(resp.text, resp.status_code)
            resp.raise_for_status()
            return resp

    def fetch_source_posts(
        self,
        source: CommunitySource,
        *,
        limit: int = 60,
        ptt_pages: int = 3,
        client: httpx.Client | None = None,
    ) -> list[GlobalCommunityPost]:
        resp = self._get(source.list_url, client=client)
        max_items = max(1, int(limit))
        if source.kind == "discourse":
            posts = parse_discourse_topic_list(resp.json(), source)
            # Also merge `/latest.json` best-effort so fresh player stories aren't buried under monthly meta debates
            latest_url = f"{source.base_url.rstrip('/')}/latest.json"
            if latest_url != source.list_url:
                try:
                    r_latest = self._get(latest_url, client=client)
                    latest_parsed = parse_discourse_topic_list(r_latest.json(), source)
                    if latest_parsed and max_items >= 20 and len(posts) > max_items - 20:
                        posts = posts[: max(1, max_items - min(20, len(latest_parsed)))]
                    seen_ids = {p.source_id for p in posts}
                    for p in latest_parsed:
                        if p.source_id not in seen_ids:
                            seen_ids.add(p.source_id)
                            posts.append(p)
                except Exception:
                    pass
        elif source.kind == "reddit_json":
            posts = parse_reddit_listing(resp.json(), source)
        elif source.kind == "reddit_atom":
            posts = parse_reddit_atom(resp.text, source)
        elif source.kind == "ptt_html":
            posts = parse_ptt_board_list(resp.text, source)
            seen_ids = {p.source_id for p in posts}
            cur_html = resp.text
            for _ in range(max(0, int(ptt_pages) - 1)):
                soup = BeautifulSoup(cur_html, "html.parser")
                prev_a = next((a for a in soup.select("a.btn.wide") if "上頁" in a.get_text()), None)
                if prev_a is None or not prev_a.get("href"):
                    break
                prev_url = urljoin(source.base_url, str(prev_a["href"]))
                try:
                    r_prev = self._get(prev_url, client=client)
                except Exception:
                    break
                cur_html = r_prev.text
                for p in parse_ptt_board_list(cur_html, source):
                    if p.source_id not in seen_ids:
                        seen_ids.add(p.source_id)
                        posts.append(p)
        else:
            raise ValueError(f"Unsupported source kind: {source.kind!r}")
        return posts[:max_items]

    @staticmethod
    def _needs_enrichment(post: GlobalCommunityPost, source: CommunitySource) -> bool:
        if source.kind == "discourse":
            # Discourse `/top.json` only carries truncated ~225-char excerpts and zero replies
            return not post.comments and (
                len(post.body) < 320 or post.body.endswith(("…", "..."))
            )
        if source.kind == "ptt_html":
            return len(post.body) < 120
        return False

    def enrich_post(
        self,
        post: GlobalCommunityPost,
        source: CommunitySource,
        *,
        client: httpx.Client | None = None,
    ) -> GlobalCommunityPost:
        if not self._needs_enrichment(post, source):
            return post
        if source.kind == "discourse":
            tid = post.source_id.rsplit(":", 1)[-1]
            detail_url = f"{source.base_url.rstrip('/')}/t/{tid}.json"
            resp = self._get(detail_url, client=client)
            return parse_discourse_topic_detail(resp.json(), post)
        if source.kind == "ptt_html" and post.url:
            resp = self._get(post.url, client=client)
            return parse_ptt_post_detail(resp.text, post)
        return post

    def scout_sources(
        self,
        *,
        cultures: Sequence[str] | None = None,
        source_ids: Sequence[str] | None = None,
        limit_per_source: int = 60,
        limit_total: int = 15,
        enrich_top_per_source: int = 8,
        existing_source_ids: set[str] | None = None,
        existing_archive_digests: Sequence[tuple[str, str]] | None = None,
        include_skipped: bool = False,
        fresh_only: bool = False,
    ) -> GlobalScoutReport:
        """Scan public regional WoW communities, enrich promising candidates, and rank cross-culturally."""
        if source_ids:
            unknown_ids = [sid for sid in source_ids if sid not in SOURCE_BY_ID]
            if unknown_ids:
                raise ValueError(f"Unknown source_id(s): {unknown_ids}. Valid: {sorted(SOURCE_BY_ID)}")
            targets = [SOURCE_BY_ID[sid] for sid in source_ids]
        else:
            valid_cultures = {s.culture_code for s in GLOBAL_COMMUNITY_SOURCES}
            wanted = set(cultures) if cultures else None
            if wanted is not None:
                unknown_c = sorted(wanted - valid_cultures)
                if unknown_c:
                    raise ValueError(f"Unknown culture(s): {unknown_c}. Valid: {sorted(valid_cultures)}")
            targets = [
                s for s in GLOBAL_COMMUNITY_SOURCES
                if (s.default_enabled or wanted is not None)
                and (wanted is None or s.culture_code in wanted)
            ]

        collected: list[GlobalCommunityPost] = []
        scanned: list[str] = []
        blocked: dict[str, str] = {}
        failed: dict[str, str] = {}

        def _scan_with_client(active_client: httpx.Client) -> None:
            for src in targets:
                try:
                    raw_posts = self.fetch_source_posts(src, limit=limit_per_source, client=active_client)
                    scanned.append(src.id)
                except CommunityAccessBlockedError as exc:
                    blocked[src.id] = str(exc)
                    continue
                except Exception as exc:
                    failed[src.id] = f"{type(exc).__name__}: {exc}"
                    continue

                prelim = rank_global_stories(
                    raw_posts,
                    existing_source_ids=existing_source_ids,
                    existing_archive_digests=existing_archive_digests,
                    include_skipped=True,
                )
                # Enrich non-SKIP fresh candidates first so saturated/off-topic rants don't starve real gems
                prelim.sort(
                    key=lambda c: (
                        c.evaluation.verdict != "SKIP",
                        not bool(c.evaluation.saturated_topics),
                        c.evaluation.total_score,
                        c.post.likes,
                    ),
                    reverse=True,
                )
                enriched_count = 0
                detail_blocked = False
                for cand in prelim:
                    post = cand.post
                    non_stub_disq = [d for d in cand.evaluation.disqualifiers if d != "title_only_stub"]
                    min_likes = 3 if src.kind == "ptt_html" else 10
                    worth_enriching = (
                        cand.evaluation.verdict != "SKIP"
                        or (not non_stub_disq and (post.likes >= min_likes or post.comments_count >= 10))
                    )
                    if (
                        not detail_blocked
                        and enrich_top_per_source > 0
                        and enriched_count < enrich_top_per_source
                        and worth_enriching
                        and self._needs_enrichment(post, src)
                    ):
                        try:
                            post = self.enrich_post(post, src, client=active_client)
                            enriched_count += 1
                        except CommunityAccessBlockedError:
                            detail_blocked = True
                        except Exception:
                            pass
                    collected.append(post)

        if self._external_client is not None:
            _scan_with_client(self._external_client)
        else:
            with httpx.Client(timeout=self.timeout, follow_redirects=True, headers=DEFAULT_GLOBAL_HEADERS) as pooled:
                _scan_with_client(pooled)

        ranked = rank_global_stories(
            collected,
            existing_source_ids=existing_source_ids,
            existing_archive_digests=existing_archive_digests,
            include_skipped=include_skipped,
            fresh_only=fresh_only,
        )
        return GlobalScoutReport(
            candidates=ranked[: max(1, int(limit_total))],
            scanned_sources=scanned,
            blocked_sources=blocked,
            failed_sources=failed,
        )
