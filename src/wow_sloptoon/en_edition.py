"""Global English Original Edition (`SlopWowToon`) pipeline and static web archive builder.

Design direction (tasteskill 2.5 — Sheet & Ink editorial manga archive):
- Ground `#FFFFFF` manga paper, `#F5F5F3` subtle surface, `#141414` crisp ink, `#1A4BE0` link accent,
  inverted `#141414` footer (95% neutral so the chibi comic art carries all the color)
- Dealt display/body pairing: `Mona Sans` + `Geist Mono`, sentence case, tight display tracking
- Hero showcases actual existing iconic comic cuts (`style_master_ep025.jpg`, `style_master_ep077.jpg`,
  and the latest episode) in crisp `2px #141414` manga panel borders, zero captions, zero stat strips
- Zero DCInside / Korean gallery references or post numbers anywhere in `/en/`
"""

from __future__ import annotations

import hashlib
import html
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote

import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from wow_sloptoon.ads_support import (
    ADS_AND_POLICY_CSS,
    POLICY_COPY,
    AdsConfig,
    load_ads_config,
    render_ad_slot_html,
    render_ads_head_tags,
    render_episode_notes_html,
    render_policy_page_html,
)
from wow_sloptoon.cast import CAST_BIBLE, CastMember, resolve_cast_member
from wow_sloptoon.composer import (
    BOT_BOX_RECT,
    EN_DEFAULT_WATERMARK_URL,
    EPILOGUE_BOX_RECT,
    PAGE_W,
    PURE_WHITE,
    TOP_PANEL_H,
    ComposeResult,
    clean_white_bg,
    compose_episode,
    extract_art_bbox,
)
from wow_sloptoon.config import DEFAULT_ARCHIVE_BASE_URL
from wow_sloptoon.models import EpisodeScript
from wow_sloptoon.reaction_pack import REACTION_PACK_CSS, STICKERS_UI, render_stickers_page_html

EN_SITE_NAME = "SlopWowToon"
EN_SITE_TAGLINE = "Original six-panel fantasy MMO comic strips"
EN_SITE_DESCRIPTION = (
    "Original six-panel fantasy MMO comic strips starring nine chibi adventurers "
    "and two tiny companions. Pure white panels, free to read in your browser."
)
EN_LEGAL_NOTICE = (
    "SlopWowToon is an unofficial fan-made comedy webcomic inspired by classic Azeroth adventures. "
    "All scripts and situations are original parody fan fiction, not affiliated with Blizzard Entertainment."
)
X_HANDLE = "@slopwowtoon"
X_PROFILE_URL = "https://x.com/slopwowtoon"


class EnEpisodeRecord(BaseModel):
    """Archive index metadata for an original English episode (`data/en/episodes.json`)."""

    model_config = ConfigDict(extra="ignore")

    episode_id: str = Field(..., description="Zero-padded English episode ID such as 'en001'.")
    episode_number: int = Field(..., ge=1, description="Sequential English episode number.")
    title: str = Field(..., description="Original English strip title.")
    subtitle: str = Field(..., description="Short English episode summary.")
    created_at: str = Field(..., description="ISO-8601 timestamp or YYYY-MM-DD publication date.")
    cut_count: int = Field(..., ge=1, description="Number of comic cuts.")
    cast_used: list[str] = Field(
        default_factory=list,
        description="Canonical cast IDs or English names appearing in this strip.",
    )
    full_image_rel: str = Field(..., description="Relative path to full vertical strip JPG.")
    thumb_image_rel: str = Field(..., description="Relative path to 4:3 card thumbnail JPG.")
    page_images_rel: list[str] = Field(
        default_factory=list,
        description="Relative paths to individual composed 2-tier page PNG files.",
    )
    x_hook: str = Field(
        default="",
        description="Optional short X (Twitter) sharing hook line for the reader Share on X button.",
    )
    story_key: str = Field(
        default="",
        description="Optional shared cross-language story key for instant language switching.",
    )
    subreddit: str = Field(
        default="",
        description="Optional source community tag (e.g. 'r/classicwow').",
    )


@dataclass(frozen=True)
class EnCastProfile:
    """English display metadata for one of the 9 chibi cast members."""

    id: str
    name: str
    race: str
    wow_class: str
    faction_label: str
    role_tag: str
    personality: str
    tags: tuple[str, ...]
    companion_name: str = ""
    companion_desc: str = ""


EN_CAST_PROFILES: dict[str, EnCastProfile] = {
    "orc_warrior": EnCastProfile(
        id="orc_warrior",
        name="Orc Warrior",
        race="Orc",
        wow_class="Warrior",
        faction_label="Horde",
        role_tag="Charge-first tank",
        personality="Charges first, asks for heals later.",
        tags=("Tank", "Charge", "Rage"),
    ),
    "undead_paladin": EnCastProfile(
        id="undead_paladin",
        name="Undead Paladin",
        race="Undead",
        wow_class="Paladin",
        faction_label="Horde",
        role_tag="Deadpan tired tank",
        personality=(
            "Perpetually exhausted under her round skull cap, yet she holds dungeon threat "
            "without flinching while delivering dry one-liners that stop raid drama cold."
        ),
        tags=("Prot", "Deadpan", "Bubble"),
    ),
    "gnome_rogue": EnCastProfile(
        id="gnome_rogue",
        name="Gnome Rogue",
        race="Gnome",
        wow_class="Rogue",
        faction_label="Alliance",
        role_tag="Chaos gremlin rogue",
        personality=(
            "Fast-talking prankster who ducks into roadside tents to dodge Stitches, "
            "yoinks quest chests mid-pull, and hits Vanish the second aggro turns."
        ),
        tags=("Stealth", "Vanish", "Quest Yoink"),
    ),
    "dwarf_hunter": EnCastProfile(
        id="dwarf_hunter",
        name="Dwarf Hunter",
        race="Dwarf",
        wow_class="Hunter",
        faction_label="Alliance",
        role_tag="Laid-back wildcard",
        personality=(
            "Watches dungeon wipes from max range, rolls Need without pausing, "
            "and lets her baby bear tank the room."
        ),
        tags=("Ranged", "Feign Death", "Pet Pull"),
        companion_name="Baby Bear",
        companion_desc="Round brown bear cub wearing a green scarf.",
    ),
    "troll_shaman": EnCastProfile(
        id="troll_shaman",
        name="Troll Shaman",
        race="Troll",
        wow_class="Shaman",
        faction_label="Horde",
        role_tag="Loud play-by-play",
        personality=(
            "High-energy chatterbox who narrates every dungeon mistake and bursts out laughing "
            "the second a cocky damage meter backfires."
        ),
        tags=("Totems", "Meters", "Loud"),
    ),
    "tauren_druid": EnCastProfile(
        id="tauren_druid",
        name="Tauren Druid",
        race="Tauren",
        wow_class="Druid",
        faction_label="Horde",
        role_tag="Soft-hearted healer",
        personality=(
            "Trusting healer who asks Mages for six stacks of water, rolls Greed on green loot, "
            "and barely survives six-hour Blackrock Depths runs."
        ),
        tags=("Resto", "OOM", "Loot Dice"),
    ),
    "nightelf_priest": EnCastProfile(
        id="nightelf_priest",
        name="Night Elf Priest",
        race="Night Elf",
        wow_class="Priest",
        faction_label="Alliance",
        role_tag="Polite threat healer",
        personality=(
            "Patient while mana lasts; cross her line once and she smiles sweetly "
            "while deciding who stops getting healed."
        ),
        tags=("Healer", "Mana", "Mind Control"),
    ),
    "human_warlock": EnCastProfile(
        id="human_warlock",
        name="Human Warlock",
        race="Human",
        wow_class="Warlock",
        faction_label="Alliance",
        role_tag="Earnest goth caster",
        personality=(
            "Spends Soul Shards summoning the entire squad to the instance, always "
            "accompanied by her starry purple Voidwalker."
        ),
        tags=("Summons", "Soul Shards", "Demo"),
        companion_name="Voidwalker",
        companion_desc="Round starry purple shadow buddy with gold bracers.",
    ),
    "skyborne_mage": EnCastProfile(
        id="skyborne_mage",
        name="Skyborne Mage",
        race="Skyborne",
        wow_class="Mage",
        faction_label="Skyborne",
        role_tag="Vending machine mage",
        personality=(
            "Wants one peaceful stroll to the Auction House without being ambushed for "
            "Arcane Intellect or conjured water."
        ),
        tags=("Arcane", "Portals", "Sheep"),
    ),
}

_EN_NAME_TO_ID: dict[str, str] = {p.name.lower(): cid for cid, p in EN_CAST_PROFILES.items()}


def resolve_en_cast_profile(raw_name: str) -> tuple[CastMember | None, EnCastProfile | None]:
    """Resolve a Korean name, English name, or cast ID to `(CastMember, EnCastProfile)`."""
    cleaned = (raw_name or "").strip()
    if not cleaned:
        return None, None
    member = resolve_cast_member(cleaned)
    if member is not None and member.id in EN_CAST_PROFILES:
        return member, EN_CAST_PROFILES[member.id]
    low = cleaned.lower()
    if low in EN_CAST_PROFILES:
        m = next((c for c in CAST_BIBLE if c.id == low), None)
        return m, EN_CAST_PROFILES[low]
    if low in _EN_NAME_TO_ID:
        cid = _EN_NAME_TO_ID[low]
        m = next((c for c in CAST_BIBLE if c.id == cid), None)
        return m, EN_CAST_PROFILES[cid]
    return None, None


def _erase_speech_bubbles_scipy(
    arr: np.ndarray,
    art_bbox: list[int] | None,
    bubble_center: list[float] | None,
) -> np.ndarray:
    """Erase 8-connected speech bubble outlines, tails, and enclosed text using `scipy.ndimage`."""
    from scipy import ndimage

    h, w, _ = arr.shape
    non_white = np.any(arr < 246, axis=2)
    struct8 = np.ones((3, 3), dtype=bool)
    conn = ndimage.binary_dilation(non_white, structure=struct8)
    labels, n_feat = ndimage.label(conn, structure=struct8)
    if n_feat == 0:
        return arr

    outside_art = np.ones((h, w), dtype=bool)
    if art_bbox and len(art_bbox) == 4:
        ax0, ay0, ax1, ay1 = [int(v) for v in art_bbox]
        outside_art[
            max(0, ay0 - 2) : min(h, ay1 + 3),
            max(0, ax0 - 2) : min(w, ax1 + 3),
        ] = False

    sat = arr.max(axis=2).astype(np.int16) - arr.min(axis=2).astype(np.int16)
    dark_neutral = (arr.max(axis=2) < 120) & (sat <= 20)

    bubble_labels: set[int] = set()
    if bubble_center and len(bubble_center) == 2:
        bx = int(np.clip(round(float(bubble_center[0])), 2, w - 3))
        by = int(np.clip(round(float(bubble_center[1])), 2, h - 3))
        for y in range(2, min(h, by + 2)):
            if dark_neutral[y, bx] and labels[y, bx] > 0:
                bubble_labels.add(int(labels[y, bx]))
                break

    for lbl in np.unique(labels[dark_neutral & outside_art]):
        if lbl > 0:
            bubble_labels.add(int(lbl))

    if not bubble_labels:
        return arr

    erase_mask = np.zeros((h, w), dtype=bool)
    for lbl in bubble_labels:
        comp = labels == lbl
        comp_ink = comp & non_white
        if int(comp_ink.sum()) == 0:
            continue
        if float((sat[comp_ink] > 28).mean()) > 0.15:
            continue
        erase_mask |= ndimage.binary_fill_holes(comp)

    erase_mask = ndimage.binary_dilation(erase_mask, structure=struct8)
    out = arr.copy()
    out[erase_mask] = 255
    return out


def extract_clean_cuts_from_episode(
    ep_dir: Path,
    out_dir: Path,
) -> dict[int, Path]:
    """Losslessly recover clean text-free artwork cuts from an existing episode's `page_*.png`."""
    ep_dir = Path(ep_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    audit_path = ep_dir / "audit.json"
    if not audit_path.exists():
        raise FileNotFoundError(f"Missing audit.json in {ep_dir}")
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    if audit.get("total_overlap_px", 1) != 0 or audit.get("total_tooltip_overlap_px", 1) != 0:
        raise ValueError(
            f"Episode {ep_dir.name} has non-zero overlap "
            f"(bubble={audit.get('total_overlap_px')}, tooltip={audit.get('total_tooltip_overlap_px')})."
        )

    page_cache: dict[int, Image.Image] = {}
    extracted: dict[int, Path] = {}

    for cut_audit in audit.get("cuts", []):
        cut_idx = int(cut_audit["cut_index"])
        page_num = int(cut_audit["page"])
        slot = str(cut_audit["slot"])
        wordless = bool(cut_audit.get("wordless", False))

        if page_num not in page_cache:
            page_path = ep_dir / f"page_{page_num}.png"
            if not page_path.exists():
                jpg_cand = ep_dir / f"page_{page_num}.jpg"
                if jpg_cand.exists():
                    page_path = jpg_cand
                else:
                    raise FileNotFoundError(f"Missing {page_path} (or .jpg)")
            with Image.open(page_path) as im:
                page_cache[page_num] = im.convert("RGB")

        page_im = page_cache[page_num]
        if slot == "top":
            slot_im = page_im.crop((0, 0, PAGE_W, TOP_PANEL_H))
        elif slot == "bottom":
            slot_im = page_im.crop(BOT_BOX_RECT)
        elif slot == "epilogue_box":
            slot_im = page_im.crop(EPILOGUE_BOX_RECT)
        else:
            raise ValueError(f"Unsupported cut slot: {slot!r}")

        arr = np.asarray(slot_im).copy()
        sh, sw, _ = arr.shape

        if slot in ("bottom", "epilogue_box"):
            b = 5
            arr[:b, :, :] = 255
            arr[sh - b :, :, :] = 255
            arr[:, :b, :] = 255
            arr[:, sw - b :, :] = 255

        tt_bbox = cut_audit.get("tooltip_bbox")
        if tt_bbox and len(tt_bbox) == 4:
            tx0, ty0, tx1, ty1 = [int(v) for v in tt_bbox]
            arr[max(0, ty0 - 5) : min(sh, ty1 + 6), max(0, tx0 - 5) : min(sw, tx1 + 6), :] = 255

        if not wordless:
            art_bbox = cut_audit.get("art_bbox")
            bub_center = cut_audit.get("bubble_center")
            arr = _erase_speech_bubbles_scipy(arr, art_bbox, bub_center)

            if art_bbox and len(art_bbox) == 4:
                ax0, ay0, ax1, ay1 = [int(v) for v in art_bbox]
                pad = 4
                keep = np.zeros((sh, sw), dtype=bool)
                keep[
                    max(0, ay0 - pad) : min(sh, ay1 + pad + 1),
                    max(0, ax0 - pad) : min(sw, ax1 + pad + 1),
                ] = True
                arr[~keep] = 255

        clean_im = clean_white_bg(Image.fromarray(arr, mode="RGB"))
        bb = extract_art_bbox(clean_im, threshold=255)
        if bb is not None:
            ax0, ay0, ax1, ay1 = bb
            cropped = clean_im.crop((ax0, ay0, ax1 + 1, ay1 + 1))
            pad_px = 28
            out_im = Image.new(
                "RGB",
                (cropped.width + pad_px * 2, cropped.height + pad_px * 2),
                PURE_WHITE,
            )
            out_im.paste(cropped, (pad_px, pad_px))
        else:
            out_im = clean_im

        cut_out_path = out_dir / f"cut_{cut_idx:02d}.png"
        out_im.save(cut_out_path, format="PNG", optimize=True)
        extracted[cut_idx] = cut_out_path

    return extracted


def load_en_episodes(en_episodes_json: Path) -> list[EnEpisodeRecord]:
    """Load and validate English original episode records from `data/en/episodes.json`."""
    en_episodes_json = Path(en_episodes_json)
    if not en_episodes_json.exists():
        return []
    raw_text = en_episodes_json.read_text(encoding="utf-8").strip()
    if not raw_text:
        return []
    payload = json.loads(raw_text)
    items = payload.get("episodes", []) if isinstance(payload, dict) else payload
    records = [EnEpisodeRecord.model_validate(item) for item in items]
    records.sort(key=lambda r: (r.episode_number, r.episode_id))
    return records


def save_en_episodes(en_episodes_json: Path, records: list[EnEpisodeRecord]) -> None:
    """Atomically persist sorted `EnEpisodeRecord` list to `data/en/episodes.json`."""
    import time

    ordered = sorted(records, key=lambda r: (r.episode_number, r.episode_id))
    en_episodes_json = Path(en_episodes_json)
    en_episodes_json.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps([r.model_dump(mode="json") for r in ordered], ensure_ascii=False, indent=2) + "\n"
    tmp_path = en_episodes_json.with_suffix(en_episodes_json.suffix + ".tmp")
    last_err: OSError | None = None
    for attempt in range(5):
        try:
            tmp_path.write_text(payload, encoding="utf-8")
            tmp_path.replace(en_episodes_json)
            return
        except OSError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    raise last_err if last_err is not None else OSError(f"Failed to save {en_episodes_json}")


def compose_en_episode(
    script: EpisodeScript,
    raw_cut_paths: Mapping[int, Path | str],
    output_dir: Path,
    *,
    episode_id: str,
    created_at: str,
    story_key: str = "",
    x_hook: str = "",
    project_root: Path | None = None,
    watermark_url: str = EN_DEFAULT_WATERMARK_URL,
) -> tuple[EnEpisodeRecord, ComposeResult]:
    """Compose one English original episode and save its `script.json`, `record.json`, and images."""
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
        watermark_url=watermark_url,
        lang="en",
    )

    cast_en: list[str] = []
    for cut in sorted(script.cuts, key=lambda c: c.cut_index):
        for raw_c in cut.characters:
            _, prof = resolve_en_cast_profile(raw_c)
            name = prof.name if prof else raw_c
            if name not in cast_en:
                cast_en.append(name)

    def _rel(p: Path) -> str:
        try:
            return p.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return p.as_posix()

    record = EnEpisodeRecord(
        episode_id=episode_id,
        episode_number=script.episode_number,
        story_key=story_key,
        title=script.source_title,
        subtitle=script.subtitle,
        created_at=created_at,
        cut_count=len(script.cuts),
        cast_used=cast_en,
        full_image_rel=_rel(result.full_image_path),
        thumb_image_rel=_rel(result.thumb_path),
        page_images_rel=[_rel(p) for p in result.page_paths],
        x_hook=x_hook or f"EP.{script.episode_number}: {script.source_title}",
    )
    (out_dir / "record.json").write_text(
        json.dumps(record.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return record, result


# ---------------------------------------------------------------------------
# Standalone English Editorial Web Archive (`site/en/`) — tasteskill 2.5
# ---------------------------------------------------------------------------

def _safe_json(obj: Any) -> str:
    return (
        json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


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


def _format_en_date(raw: str) -> str:
    s = (raw or "").strip()
    if len(s) >= 10 and s[4:5] == "-" and s[7:8] == "-":
        return s[:10]
    return s or "2026-12-04"


_EN_STYLE_CSS = """/* SlopWowToon English Edition — tasteskill 2.5 Sheet & Ink System */
:root {
  --bg: #ffffff;
  --surface: #f5f5f3;
  --ink: #141414;
  --muted: #5c5f66;
  --line: rgba(20, 20, 20, 0.14);
  --line-strong: #141414;
  --accent: #1a4be0;
  --accent-hover: #1338ab;
  --font-display: "Mona Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  --font-body: "Mona Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  --font-mono: "Geist Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
  --nav-h: 68px;
  --gut: 48px;
  --wrap-max: 1240px;
  --r-panel: 2px;
  --r-ctrl: 4px;
}

*, *::before, *::after {
  box-sizing: border-box;
}

[hidden] {
  display: none !important;
}

html {
  background: var(--bg);
  color: var(--ink);
  font-family: var(--font-body);
  font-size: 16px;
  line-height: 1.6;
  -webkit-font-smoothing: antialiased;
  max-width: 100%;
  overflow-x: clip;
}

body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  min-height: 100svh;
  max-width: 100%;
  overflow-x: clip;
  display: flex;
  flex-direction: column;
}

img {
  display: block;
  max-width: 100%;
  height: auto;
}

a {
  color: inherit;
  text-decoration: none;
}

a:focus-visible,
button:focus-visible,
input:focus-visible,
select:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.wrap {
  width: min(100% - 2 * var(--gut), var(--wrap-max));
  margin-inline: auto;
}

.skip-link {
  position: fixed;
  top: -80px;
  left: 16px;
  z-index: 100;
  background: var(--ink);
  color: #ffffff;
  padding: 10px 16px;
  border-radius: var(--r-ctrl);
  font-size: 14px;
  font-weight: 600;
}
.skip-link:focus {
  top: 12px;
}

.read-progress {
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 2px;
  z-index: 50;
  background: transparent;
}
.read-progress-bar {
  height: 100%;
  width: 0;
  background: var(--ink);
}

/* ---------- Navigation (fixed, opaque, single hairline) ---------- */
.en-nav {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  height: var(--nav-h);
  z-index: 30;
  background: #ffffff;
  border-bottom: 1px solid var(--line);
}

.en-nav-inner {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
}

.en-brand {
  font-family: var(--font-display);
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.035em;
  color: var(--ink);
  white-space: nowrap;
}

.en-nav-links {
  display: flex;
  align-items: center;
  gap: 28px;
}

.en-nav-link {
  font-size: 15px;
  font-weight: 500;
  color: var(--muted);
  padding: 10px 0;
  position: relative;
  background: none;
  border: 0;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: color 0.16s ease;
}

.en-nav-link:hover,
.en-nav-link[aria-current="page"] {
  color: var(--ink);
}

.en-nav-link[aria-current="page"]::after {
  content: "";
  position: absolute;
  left: 0;
  right: 0;
  bottom: 4px;
  height: 2px;
  background: var(--ink);
}

/* ---------- Buttons (one strict system: solid primary + 1.5px outline secondary) ---------- */
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 44px;
  padding: 0 22px;
  border-radius: var(--r-ctrl);
  font-family: var(--font-body);
  font-size: 15px;
  font-weight: 600;
  line-height: 1;
  cursor: pointer;
  white-space: nowrap;
  transition: transform 0.15s ease, background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}

.btn:active {
  transform: translateY(1px);
}

.btn-primary {
  background: var(--ink);
  color: #ffffff;
  border: 1.5px solid var(--ink);
}

.btn-primary:hover {
  background: #2b2b2b;
  border-color: #2b2b2b;
  transform: translateY(-1px);
}

.btn-secondary {
  background: #ffffff;
  color: var(--ink);
  border: 1.5px solid var(--ink);
}

.btn-secondary:hover {
  background: var(--surface);
  transform: translateY(-1px);
}

.btn-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}

/* ---------- Main shell ---------- */
.en-main {
  flex: 1 0 auto;
  padding-top: var(--nav-h);
  min-width: 0;
  max-width: 100%;
}

/* ---------- Screen 1: Editorial Split Hero ---------- */
.en-hero {
  display: flex;
  align-items: center;
  padding: 56px 0 64px;
  border-bottom: 1px solid var(--line);
}

.hero-split {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 24px;
  align-items: center;
}

.hero-copy {
  grid-column: 1 / span 5;
  min-width: 0;
}

.hero-meta-line {
  font-family: var(--font-mono);
  font-size: 13px;
  font-weight: 500;
  color: var(--muted);
  margin: 0 0 14px;
}

.hero-h1 {
  font-family: var(--font-display);
  font-size: clamp(2.6rem, 4.6vw, 4.1rem);
  font-weight: 700;
  line-height: 1.02;
  letter-spacing: -0.042em;
  color: var(--ink);
  margin: 0 0 28px;
  overflow-wrap: break-word;
}

.hero-lead {
  font-size: 17px;
  line-height: 1.62;
  color: var(--muted);
  margin: 0 0 32px;
  max-width: 44ch;
}

.hero-manga-spread {
  grid-column: 6 / span 7;
  display: grid;
  grid-template-columns: 1.12fr 0.5fr 0.5fr;
  grid-template-rows: 220px 220px;
  gap: 14px;
}

.manga-panel {
  display: flex;
  align-items: center;
  justify-content: center;
  background: #ffffff;
  border: 2.5px solid var(--line-strong);
  border-radius: var(--r-panel);
  overflow: hidden;
  padding: 10px;
  transition: transform 0.2s ease;
}

.manga-panel--tall {
  grid-column: 1;
  grid-row: 1 / span 2;
  padding: 14px;
}

.manga-panel--wide {
  grid-column: 2 / span 2;
  grid-row: 1;
  padding: 0 8px;
  align-items: flex-end;
}

.manga-panel--bust {
  padding: 6px 6px 0;
  align-items: flex-end;
}

.manga-panel img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  transition: transform 0.28s ease;
}

.manga-panel--bust img {
  object-position: center bottom;
}

a.manga-panel:hover {
  transform: translateY(-2px);
}

a.manga-panel:hover img {
  transform: scale(1.025);
}

/* ---------- Hero entrance (once on load, respects reduced motion) ---------- */
@keyframes enEnter {
  from {
    opacity: 0;
    transform: translateY(10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

[data-enter] {
  animation: enEnter 0.48s cubic-bezier(0.22, 1, 0.36, 1) both;
}

@media (prefers-reduced-motion: reduce) {
  [data-enter] {
    animation: none;
  }
  .btn,
  .manga-panel,
  .manga-panel img,
  .strip-card,
  .strip-card img {
    transition: none;
  }
}

/* ---------- Screen 2: Archive Grid ---------- */
.en-section {
  padding: 88px 0 96px;
}

.section-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 28px;
}

.section-h2 {
  font-family: var(--font-display);
  font-size: clamp(1.75rem, 2.4vw, 2.25rem);
  font-weight: 600;
  letter-spacing: -0.032em;
  line-height: 1.12;
  margin: 0 0 8px;
}

.section-sub {
  font-size: 16px;
  color: var(--muted);
  margin: 0;
}

.archive-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.en-input,
.en-select {
  height: 44px;
  max-width: 100%;
  min-width: 0;
  padding: 0 14px;
  border: 1px solid var(--line);
  border-radius: var(--r-ctrl);
  background: var(--surface);
  color: var(--ink);
  font-family: var(--font-body);
  font-size: 15px;
}

.en-select {
  text-overflow: ellipsis;
}

.en-input {
  width: 240px;
}

.en-input:focus,
.en-select:focus {
  background: #ffffff;
  border-color: var(--ink);
}

.cast-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  padding-bottom: 28px;
  margin-bottom: 32px;
  border-bottom: 1px solid var(--line);
}

.cast-tab {
  min-height: 36px;
  padding: 0 11px;
  border: 1px solid var(--line);
  border-radius: var(--r-ctrl);
  background: #ffffff;
  color: var(--muted);
  font-family: var(--font-body);
  font-size: 13.5px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
}

.cast-tab:hover {
  border-color: var(--ink);
  color: var(--ink);
}

.cast-tab.is-active {
  background: var(--ink);
  border-color: var(--ink);
  color: #ffffff;
}

.strip-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 24px;
}

.strip-card {
  display: flex;
  flex-direction: column;
  background: #ffffff;
  border: 1.5px solid var(--line-strong);
  border-radius: var(--r-panel);
  overflow: hidden;
  transition: transform 0.18s ease;
}

.strip-card:hover {
  transform: translateY(-2px);
}

.strip-card-link {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.strip-thumb-box {
  aspect-ratio: 4 / 3;
  background: #ffffff;
  overflow: hidden;
  border-bottom: 1px solid var(--line);
  padding: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.strip-thumb-box img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  transition: transform 0.25s ease;
}

.strip-card:hover .strip-thumb-box img {
  transform: scale(1.025);
}

.strip-body {
  padding: 20px 20px 22px;
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  gap: 8px;
  min-width: 0;
  overflow-wrap: break-word;
}

.strip-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-family: var(--font-mono);
  font-size: 13px;
  color: var(--muted);
}

.strip-read-mark {
  color: var(--accent);
  font-weight: 500;
}

.strip-title {
  font-family: var(--font-display);
  font-size: 20px;
  font-weight: 600;
  letter-spacing: -0.024em;
  line-height: 1.25;
  margin: 2px 0 0;
  color: var(--ink);
}

.strip-sub {
  font-size: 15px;
  line-height: 1.55;
  color: var(--muted);
  margin: 0;
}

.strip-cast-line {
  margin-top: auto;
  padding-top: 12px;
  font-size: 13px;
  color: var(--muted);
}

.empty-state {
  text-align: left;
  padding: 48px 0;
  border-top: 1px solid var(--line);
}

.empty-state p {
  margin: 0 0 16px;
  font-size: 16px;
  color: var(--muted);
}

/* ---------- Episode Reader ---------- */
.reader-wrap {
  width: min(100% - 2 * var(--gut), 940px);
  margin-inline: auto;
  padding: 36px 0 96px;
}

.reader-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 20px;
  margin-bottom: 32px;
  border-bottom: 1px solid var(--line);
}

.text-link {
  font-size: 15px;
  font-weight: 500;
  color: var(--accent);
  display: inline-flex;
  align-items: center;
  min-height: 44px;
}

.text-link:hover {
  color: var(--accent-hover);
  text-decoration: underline;
  text-underline-offset: 4px;
}

.reader-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  min-width: 0;
  max-width: 100%;
}

.reader-tools .en-select {
  max-width: min(100%, 340px);
}

.seg-toggle {
  display: inline-flex;
  border: 1px solid var(--ink);
  border-radius: var(--r-ctrl);
  overflow: hidden;
}

.mode-btn {
  min-height: 40px;
  padding: 0 14px;
  border: 0;
  background: #ffffff;
  color: var(--ink);
  font-family: var(--font-body);
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
}

.mode-btn.is-active {
  background: var(--ink);
  color: #ffffff;
}

.reader-head {
  margin-bottom: 36px;
}

.reader-kicker {
  font-family: var(--font-mono);
  font-size: 13px;
  color: var(--muted);
  margin: 0 0 12px;
}

.reader-h1 {
  font-family: var(--font-display);
  font-size: clamp(2rem, 3.2vw, 2.75rem);
  font-weight: 600;
  letter-spacing: -0.035em;
  line-height: 1.1;
  margin: 0 0 14px;
  overflow-wrap: break-word;
}

.reader-lead {
  font-size: 17px;
  color: var(--muted);
  margin: 0 0 22px;
  max-width: 60ch;
}

.reader-head-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.cast-inline-links {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  font-size: 14px;
  font-weight: 500;
}

.cast-inline-links a {
  color: var(--muted);
  border-bottom: 1px solid var(--line);
  padding-bottom: 2px;
}

.cast-inline-links a:hover {
  color: var(--ink);
  border-color: var(--ink);
}

.comic-stage {
  margin: 0 auto 48px;
  max-width: 100%;
  background: #ffffff;
}

.reader-full-img,
.reader-page-img {
  display: block;
  width: 100%;
  max-width: min(100%, 900px);
  height: auto;
  margin-inline: auto;
  background: #ffffff;
}

.reader-pages-view {
  display: flex;
  flex-direction: column;
  gap: 32px;
}

.reader-pages-view[hidden] {
  display: none;
}

.reader-page-item {
  margin: 0;
}

.reader-action-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 28px 0;
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  margin-bottom: 40px;
}

.reader-action-copy {
  font-size: 16px;
  color: var(--ink);
  font-weight: 500;
  margin: 0;
}

.pager-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 72px;
}

.pager-card {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 16px;
  min-width: 0;
  border: 1.5px solid var(--line-strong);
  border-radius: var(--r-panel);
  background: #ffffff;
  transition: transform 0.16s ease;
}

.pager-card > div {
  min-width: 0;
  overflow-wrap: break-word;
}

.pager-card:hover {
  transform: translateY(-2px);
}

.pager-card.is-disabled {
  border-color: var(--line);
  color: var(--muted);
  pointer-events: none;
}

.pager-thumb {
  width: 88px;
  height: 66px;
  object-fit: contain;
  flex-shrink: 0;
  background: #ffffff;
}

.pager-dir {
  display: block;
  font-family: var(--font-mono);
  font-size: 13px;
  color: var(--muted);
  margin-bottom: 4px;
}

.pager-title {
  display: block;
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.3;
}

.pager-next {
  justify-content: space-between;
  text-align: right;
}

.recommend-block {
  padding-top: 8px;
}

/* ---------- Cast Page ---------- */
.cast-head {
  padding: 56px 0 40px;
  border-bottom: 1px solid var(--line);
}

.cast-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 24px;
}

.cast-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  scroll-margin-top: 96px;
  border: 1.5px solid var(--line-strong);
  border-radius: var(--r-panel);
  background: #ffffff;
  padding: 22px;
  gap: 14px;
}

.cast-top {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}

.cast-top > div {
  min-width: 0;
  overflow-wrap: break-word;
}

.cast-portrait {
  width: 84px;
  height: 84px;
  object-fit: cover;
  border: 1px solid var(--line);
  border-radius: var(--r-panel);
  flex-shrink: 0;
  background: #ffffff;
}

.cast-code {
  font-family: var(--font-mono);
  font-size: 13px;
  color: var(--muted);
  margin: 0 0 4px;
}

.cast-name {
  font-family: var(--font-display);
  font-size: 20px;
  font-weight: 600;
  letter-spacing: -0.02em;
  margin: 0 0 2px;
}

.cast-role {
  font-size: 14px;
  color: var(--muted);
  margin: 0;
}

.cast-bio {
  font-size: 15px;
  line-height: 1.58;
  color: var(--ink);
  margin: 0;
}

.sheet-btn {
  display: block;
  width: 100%;
  padding: 8px;
  background: #ffffff;
  border: 1px solid var(--line);
  border-radius: var(--r-panel);
  cursor: pointer;
  transition: border-color 0.15s ease;
}

.sheet-btn:hover {
  border-color: var(--ink);
}

.sheet-btn img {
  width: 100%;
  aspect-ratio: 16 / 9;
  object-fit: contain;
}

.cast-foot {
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 14px;
}

.cast-count {
  font-family: var(--font-mono);
  font-size: 13px;
  color: var(--muted);
}

/* ---------- Lightbox ---------- */
.lightbox {
  position: fixed;
  inset: 0;
  z-index: 80;
  background: rgba(20, 20, 20, 0.9);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
}

.lightbox[hidden] {
  display: none;
}

.lightbox-inner {
  max-width: 1080px;
  width: 100%;
  background: #ffffff;
  padding: 16px;
  border-radius: var(--r-panel);
}

.lightbox-close {
  position: fixed;
  top: 20px;
  right: 24px;
  min-width: 44px;
  min-height: 44px;
  border: 1px solid rgba(255, 255, 255, 0.35);
  border-radius: var(--r-ctrl);
  background: var(--ink);
  color: #ffffff;
  font-size: 18px;
  cursor: pointer;
}

/* ---------- Footer (Inverted Sheet & Ink) ---------- */
.en-footer {
  background: var(--ink);
  color: #ffffff;
  padding: 64px 0 40px;
  margin-top: auto;
}

.footer-top {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 32px;
  padding-bottom: 40px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.16);
}

.footer-brand {
  font-family: var(--font-display);
  font-size: 28px;
  font-weight: 600;
  letter-spacing: -0.035em;
  margin: 0 0 10px;
}

.footer-desc {
  font-size: 15px;
  color: rgba(255, 255, 255, 0.72);
  margin: 0;
  max-width: 46ch;
}

.footer-links {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  font-size: 15px;
  font-weight: 500;
}

.footer-links a {
  color: rgba(255, 255, 255, 0.86);
  padding: 8px 0;
}

.footer-links a:hover {
  color: #ffffff;
  text-decoration: underline;
  text-underline-offset: 4px;
}

.footer-legal {
  padding-top: 24px;
  font-size: 13px;
  line-height: 1.6;
  color: rgba(255, 255, 255, 0.62);
}

.footer-legal p {
  margin: 0;
}

.toast {
  position: fixed;
  bottom: 24px;
  right: 16px;
  max-width: calc(100vw - 32px);
  z-index: 90;
  background: var(--ink);
  color: #ffffff;
  padding: 12px 18px;
  border-radius: var(--r-ctrl);
  font-size: 14px;
  font-weight: 500;
}

/* ---------- Responsive (1024, 768, 390) ---------- */
@media (max-width: 1080px) {
  .strip-grid,
  .cast-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .hero-copy {
    grid-column: 1 / -1;
  }
  .hero-manga-spread {
    grid-column: 1 / -1;
    grid-template-rows: 200px 200px;
  }
}

@media (max-width: 680px) {
  :root {
    --gut: 16px;
    --nav-h: 60px;
  }
  .en-nav {
    position: sticky;
    top: 0;
    height: auto;
  }
  .en-main {
    padding-top: 0;
  }
  .en-brand {
    font-size: 17px;
  }
  .en-nav-inner {
    flex-wrap: wrap;
    padding: 8px 0;
    gap: 4px 10px;
  }
  .en-nav-links {
    width: 100%;
    flex-wrap: wrap;
    justify-content: flex-start;
    gap: 2px 14px;
    min-width: 0;
  }
  .en-nav-link {
    font-size: 13.5px;
    padding: 6px 0;
  }
  .en-nav-links .lang-switcher {
    margin-left: auto;
  }
  .en-nav-random,
  .en-nav-follow {
    display: none;
  }
  .en-nav-links .btn {
    min-height: 36px;
    padding: 0 12px;
    font-size: 13px;
  }
  .btn {
    max-width: 100%;
    white-space: normal;
    text-align: center;
  }
  .en-hero {
    min-height: auto;
    padding: 28px 0 40px;
  }
  .hero-manga-spread {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-template-rows: 170px;
    gap: 10px;
  }
  .manga-panel--tall {
    grid-column: 1;
    grid-row: 1;
    padding: 8px;
  }
  .manga-panel--wide {
    grid-column: 2;
    grid-row: 1;
    padding: 0 4px;
  }
  .manga-panel--mobile-hide {
    display: none;
  }
  .strip-grid,
  .cast-grid,
  .pager-grid {
    grid-template-columns: 1fr;
  }
  .en-input,
  .en-select {
    width: 100%;
    max-width: 100%;
  }
  .archive-controls {
    width: 100%;
  }
  .archive-controls > * {
    min-width: 0;
    max-width: 100%;
  }
  .reader-wrap {
    padding: 20px 0 64px;
  }
  .reader-bar {
    align-items: stretch;
    gap: 10px;
    padding-bottom: 16px;
    margin-bottom: 24px;
  }
  .reader-tools {
    width: 100%;
  }
  .reader-tools .en-select {
    width: 100%;
    max-width: 100%;
    flex: 1 1 100%;
  }
  .en-hero .btn-row .btn {
    width: 100%;
  }
}
"""

_EN_APP_JS = r"""(function () {
  "use strict";

  var DATA = window.__SLOPWOW_EN__ || { episodes: [], rootPrefix: "", currentEpisodeId: "" };
  var READ_KEY = DATA.readKey || "slopwow_en_read_v1";
  var I18N = DATA.i18n || {};

  function fmtMsg(tpl, fallback, vars) {
    var out = tpl || fallback;
    Object.keys(vars || {}).forEach(function (k) {
      out = out.split("{" + k + "}").join(String(vars[k]));
    });
    return out;
  }

  function loadReadSet() {
    try {
      var raw = window.localStorage.getItem(READ_KEY);
      var parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      return [];
    }
  }

  function markEpisodeRead(epId) {
    if (!epId) return;
    try {
      var list = loadReadSet();
      if (list.indexOf(epId) === -1) {
        list.push(epId);
        if (list.length > 300) list = list.slice(list.length - 300);
        window.localStorage.setItem(READ_KEY, JSON.stringify(list));
      }
    } catch (e) {}
  }

  function applyReadMarks(rootEl) {
    var readSet = loadReadSet();
    if (!readSet.length) return;
    (rootEl || document).querySelectorAll(".strip-card[data-id]").forEach(function (card) {
      var id = card.getAttribute("data-id");
      var mark = card.querySelector(".strip-read-mark");
      if (mark && id && readSet.indexOf(id) !== -1) {
        mark.hidden = false;
      }
    });
  }

  function showToast(msg) {
    var el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(el._timer);
    el._timer = setTimeout(function () {
      el.hidden = true;
    }, 2200);
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve) {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); } catch (e) {}
      document.body.removeChild(ta);
      resolve();
    });
  }

  function epHref(rootPrefix, epId) {
    return (rootPrefix || "") + "episodes/" + encodeURIComponent(epId) + ".html";
  }

  function initRandomButtons() {
    var episodes = DATA.episodes || [];
    if (!episodes.length) return;
    var rootPrefix = DATA.rootPrefix || "";
    var currentId = DATA.currentEpisodeId || "";
    document.querySelectorAll(".js-random-ep").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var pool = episodes.filter(function (e) { return e.episode_id !== currentId; });
        if (!pool.length) pool = episodes;
        var pick = pool[Math.floor(Math.random() * pool.length)];
        if (pick) window.location.href = epHref(rootPrefix, pick.episode_id);
      });
    });
  }

  function initHomePage() {
    var grid = document.getElementById("episodeGrid");
    var searchInput = document.getElementById("searchInput");
    var castBar = document.getElementById("castFilterBar");
    var sortSelect = document.getElementById("sortSelect");
    var resultMeta = document.getElementById("resultCountMeta");
    var emptyState = document.getElementById("emptyState");
    var resetBtn = document.getElementById("resetFiltersBtn");
    if (!grid) return;

    var cards = Array.prototype.slice.call(grid.querySelectorAll(".strip-card"));
    var activeCast = "";
    var params = new URLSearchParams(window.location.search);
    if (params.get("cast")) activeCast = params.get("cast");

    function updateTabs() {
      if (!castBar) return;
      castBar.querySelectorAll(".cast-tab").forEach(function (btn) {
        var val = btn.getAttribute("data-cast") || "";
        var match = val === activeCast;
        btn.classList.toggle("is-active", match);
        btn.setAttribute("aria-pressed", match ? "true" : "false");
      });
    }

    function applyFilters() {
      var q = (searchInput ? searchInput.value : "").trim().toLowerCase();
      var sortMode = sortSelect ? sortSelect.value : "newest";
      var sorted = cards.slice().sort(function (a, b) {
        var na = parseInt(a.getAttribute("data-num") || "0", 10);
        var nb = parseInt(b.getAttribute("data-num") || "0", 10);
        return sortMode === "oldest" ? na - nb : nb - na;
      });
      var visible = 0;
      sorted.forEach(function (card) {
        var title = card.getAttribute("data-title") || "";
        var sub = card.getAttribute("data-sub") || "";
        var castList = (card.getAttribute("data-cast") || "").split("|");
        var okSearch = !q || title.indexOf(q) !== -1 || sub.indexOf(q) !== -1 || castList.join(" ").toLowerCase().indexOf(q) !== -1;
        var okCast = !activeCast || castList.indexOf(activeCast) !== -1;
        var show = okSearch && okCast;
        card.hidden = !show;
        if (show) visible += 1;
        grid.appendChild(card);
      });
      if (resultMeta) {
        resultMeta.textContent = fmtMsg(I18N.countFmt, "{v} of {t} strips", { v: visible, t: cards.length });
      }
      if (emptyState) emptyState.hidden = visible > 0;
    }

    if (castBar) {
      castBar.addEventListener("click", function (ev) {
        var btn = ev.target.closest(".cast-tab");
        if (!btn) return;
        activeCast = btn.getAttribute("data-cast") || "";
        updateTabs();
        applyFilters();
      });
    }
    if (searchInput) searchInput.addEventListener("input", applyFilters);
    if (sortSelect) sortSelect.addEventListener("change", applyFilters);
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        activeCast = "";
        if (searchInput) searchInput.value = "";
        if (sortSelect) sortSelect.value = "newest";
        updateTabs();
        applyFilters();
      });
    }

    updateTabs();
    applyFilters();
    applyReadMarks(grid);
  }

  function initEpisodePage() {
    var episodes = DATA.episodes || [];
    var rootPrefix = DATA.rootPrefix || "";
    var currentId = DATA.currentEpisodeId || "";
    var currentIdx = -1;
    for (var i = 0; i < episodes.length; i += 1) {
      if (episodes[i].episode_id === currentId) {
        currentIdx = i;
        break;
      }
    }
    if (currentIdx === -1 && episodes.length) currentIdx = episodes.length - 1;
    var ep = episodes[currentIdx];
    if (!ep) return;
    markEpisodeRead(ep.episode_id);

    var prevEp = currentIdx > 0 ? episodes[currentIdx - 1] : null;
    var nextEp = currentIdx < episodes.length - 1 ? episodes[currentIdx + 1] : null;

    var fullView = document.getElementById("readerFullView");
    var pagesView = document.getElementById("readerPagesView");
    document.querySelectorAll(".mode-btn[data-mode]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var mode = btn.getAttribute("data-mode");
        document.querySelectorAll(".mode-btn[data-mode]").forEach(function (b) {
          var active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
        if (fullView) fullView.hidden = mode !== "full";
        if (pagesView) pagesView.hidden = mode !== "pages";
      });
    });

    document.querySelectorAll(".js-share-url").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var url = btn.getAttribute("data-share-url") || window.location.href;
        var orig = btn.textContent;
        copyText(url).then(function () {
          showToast(I18N.copiedToast || "Copied link to clipboard");
          btn.textContent = I18N.copied || "Copied";
          clearTimeout(btn._t);
          btn._t = setTimeout(function () { btn.textContent = orig; }, 1800);
        });
      });
    });

    var jumpSelect = document.getElementById("epJumpSelect");
    if (jumpSelect) {
      jumpSelect.value = ep.episode_id;
      jumpSelect.addEventListener("change", function () {
        if (jumpSelect.value && jumpSelect.value !== ep.episode_id) {
          window.location.href = epHref(rootPrefix, jumpSelect.value);
        }
      });
    }

    var progressBar = document.getElementById("readProgressBar");
    if (progressBar) {
      var updateBar = function () {
        var maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
        var pct = Math.min(100, Math.max(0, (window.scrollY / maxScroll) * 100));
        progressBar.style.width = pct.toFixed(1) + "%";
      };
      window.addEventListener("scroll", updateBar, { passive: true });
      updateBar();
    }

    document.addEventListener("keydown", function (ev) {
      if (ev.target && /INPUT|TEXTAREA|SELECT/.test(ev.target.tagName)) return;
      if (ev.key === "ArrowLeft" && prevEp) {
        window.location.href = epHref(rootPrefix, prevEp.episode_id);
      } else if (ev.key === "ArrowRight" && nextEp) {
        window.location.href = epHref(rootPrefix, nextEp.episode_id);
      }
    });

    applyReadMarks(document);
  }

  function initCastPage() {
    var factionFilter = document.getElementById("castFactionFilter");
    var castGrid = document.getElementById("castGrid");
    var castCountMeta = document.getElementById("castCountMeta");
    if (factionFilter && castGrid) {
      var cards = Array.prototype.slice.call(castGrid.querySelectorAll(".cast-card"));
      var defaultMeta = castCountMeta ? castCountMeta.textContent : "";
      factionFilter.addEventListener("click", function (ev) {
        var btn = ev.target.closest(".cast-tab");
        if (!btn) return;
        var faction = btn.getAttribute("data-faction") || "";
        factionFilter.querySelectorAll(".cast-tab").forEach(function (b) {
          var active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
        var visible = 0;
        cards.forEach(function (c) {
          var show = !faction || c.getAttribute("data-faction") === faction;
          c.hidden = !show;
          if (show) visible += 1;
        });
        if (castCountMeta) {
          castCountMeta.textContent = faction
            ? fmtMsg(I18N.castFmt, "{v} of {t} characters", { v: visible, t: cards.length })
            : defaultMeta;
        }
      });
    }

    var lightbox = document.getElementById("lightbox");
    var lightboxImg = document.getElementById("lightboxImg");
    var lightboxClose = document.getElementById("lightboxClose");
    if (lightbox && lightboxImg) {
      var closeLb = function () {
        lightbox.hidden = true;
        lightboxImg.removeAttribute("src");
        document.body.style.overflow = "";
      };
      document.querySelectorAll("[data-lightbox-src]").forEach(function (el) {
        el.addEventListener("click", function () {
          var src = el.getAttribute("data-lightbox-src");
          var img = el.querySelector("img");
          if (!src) return;
          lightboxImg.src = src;
          lightboxImg.alt = img ? img.alt : "Character turnaround";
          lightbox.hidden = false;
          document.body.style.overflow = "hidden";
        });
      });
      if (lightboxClose) lightboxClose.addEventListener("click", closeLb);
      lightbox.addEventListener("click", function (ev) {
        if (ev.target === lightbox) closeLb();
      });
      document.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape" && !lightbox.hidden) closeLb();
      });
    }
  }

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

  document.addEventListener("DOMContentLoaded", function () {
    var page = document.body.getAttribute("data-page");
    if (page === "home") initHomePage();
    if (page === "episode") initEpisodePage();
    if (page === "cast") initCastPage();
    initRandomButtons();
    initLangSwitcher();
  });
})();
"""


def _en_head_assets(root_to_site: str, root_to_en: str, en_css_qs: str, *, ads_head: str = "") -> str:
    lines = [
        '  <meta name="theme-color" content="#ffffff">',
        '  <meta name="page-type" content="product">',
        '  <meta name="site-kind" content="other">',
        f'  <link rel="icon" href="{root_to_site}assets/favicon.svg" type="image/svg+xml">',
        '  <link rel="preconnect" href="https://fonts.googleapis.com">',
        '  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
        '  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Mona+Sans:wght@400;500;600;700&family=Geist+Mono:wght@400;500&display=swap">',
        f'  <link rel="stylesheet" href="{root_to_en}assets/en_style.css{en_css_qs}">',
    ]
    if ads_head:
        lines.append(ads_head)
    return "\n".join(lines)


def _en_social_meta(
    *,
    title: str,
    description: str,
    og_type: str,
    en_path_from_site_root: str,
    image_rel_from_site_root: str,
    base_url: str,
    root_to_site: str,
    page_kind: str = "index",
    sibling_episode_urls: Mapping[str, str] | None = None,
) -> str:
    from wow_sloptoon.global_editions import render_hreflang_links

    clean_base = (base_url or "").strip().rstrip("/")
    page_url = (
        f"{clean_base}/{en_path_from_site_root.lstrip('/')}"
        if clean_base
        else en_path_from_site_root
    )
    img_clean = image_rel_from_site_root.split("?", 1)[0].lstrip("/")
    img_url = f"{clean_base}/{img_clean}" if clean_base else f"{root_to_site}{img_clean}"

    lines = [
        f'  <meta name="description" content="{html.escape(description)}">',
        f'  <meta property="og:site_name" content="{html.escape(EN_SITE_NAME)}">',
        '  <meta property="og:locale" content="en_US">',
        f'  <meta property="og:type" content="{html.escape(og_type)}">',
        f'  <meta property="og:title" content="{html.escape(title)}">',
        f'  <meta property="og:description" content="{html.escape(description)}">',
        f'  <meta property="og:url" content="{html.escape(page_url)}">',
        f'  <meta property="og:image" content="{html.escape(img_url)}">',
        '  <meta name="twitter:card" content="summary_large_image">',
        f'  <meta name="twitter:site" content="{html.escape(X_HANDLE)}">',
        f'  <meta name="twitter:creator" content="{html.escape(X_HANDLE)}">',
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


def _en_nav(
    active: str,
    root_to_en: str = "",
    *,
    root_to_site: str = "../",
    sibling_episode_urls: Mapping[str, str] | None = None,
) -> str:
    from wow_sloptoon.global_editions import render_lang_switcher_html

    home_curr = ' aria-current="page"' if active == "home" else ""
    stickers_curr = ' aria-current="page"' if active == "stickers" else ""
    cast_curr = ' aria-current="page"' if active == "cast" else ""
    switcher = render_lang_switcher_html(
        "en",
        root_to_site,
        page_kind=(active if active in ("episode", "cast", "stickers", "about", "privacy") else "index"),
        sibling_episode_urls=sibling_episode_urls,
        aria_label="Select language",
    )
    return f"""
    <header class="en-nav">
      <div class="wrap en-nav-inner">
        <a class="skip-link" href="#main-content">Skip to content</a>
        <a class="en-brand" href="{root_to_en}index.html">{EN_SITE_NAME}</a>
        <nav class="en-nav-links" aria-label="Primary navigation">
          <a class="en-nav-link" href="{root_to_en}index.html"{home_curr}>Strips</a>
          <a class="en-nav-link" href="{root_to_en}stickers.html"{stickers_curr}>Stickers</a>
          <a class="en-nav-link" href="{root_to_en}cast.html"{cast_curr}>Cast</a>
          <button type="button" class="en-nav-link en-nav-random js-random-ep">Random</button>
          {switcher}
          <a class="btn btn-primary en-nav-follow" href="{X_PROFILE_URL}" target="_blank" rel="noopener noreferrer">Follow on X</a>
        </nav>
      </div>
    </header>
    """.strip()


def _en_footer(
    total_episodes: int,
    root_to_en: str = "",
    *,
    root_to_site: str = "../",
    page_kind: str = "index",
    sibling_episode_urls: Mapping[str, str] | None = None,
) -> str:
    from wow_sloptoon.global_editions import render_footer_lang_bar_html

    lang_bar = render_footer_lang_bar_html(
        "en",
        root_to_site,
        label="Languages",
        page_kind=page_kind,
        sibling_episode_urls=sibling_episode_urls,
    )
    return f"""
    <footer class="en-footer">
      <div class="wrap">
        <div class="footer-top">
          <div>
            <p class="footer-brand">{EN_SITE_NAME}</p>
          </div>
          <div class="footer-links">
            <a href="{root_to_en}index.html">All strips</a>
            <a href="{root_to_en}stickers.html">Reaction stickers</a>
            <a href="{root_to_en}cast.html">Meet the cast</a>
            <a href="{root_to_en}about.html">About</a>
            <a href="{root_to_en}privacy.html">Privacy</a>
            <a href="{X_PROFILE_URL}" target="_blank" rel="noopener noreferrer">X ({X_HANDLE})</a>
          </div>
        </div>
        {lang_bar}
        <div class="footer-legal">
          <p>{EN_LEGAL_NOTICE}</p>
        </div>
      </div>
    </footer>
    <div id="toast" class="toast" role="status" aria-live="polite" hidden></div>
    """.strip()


def _en_episode_card(ep: dict[str, Any], *, root_to_en: str = "", include_filter_attrs: bool = False) -> str:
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
    href = f"{root_to_en}episodes/{html.escape(ep['episode_id'])}.html"
    cast_text = " · ".join(ep["cast_used"])
    return f"""
            <article class="strip-card"{filter_attrs}>
              <a class="strip-card-link" href="{href}">
                <div class="strip-thumb-box">
                  <img src="{root_to_en}{html.escape(ep['thumb_image'])}" alt="EP.{ep['episode_number']:02d} {html.escape(ep['title'])}" width="800" height="600" loading="lazy" decoding="async">
                </div>
                <div class="strip-body">
                  <div class="strip-meta">
                    <span>EP.{ep['episode_number']:02d} · {ep['cut_count']} panels</span>
                    <span class="strip-read-mark" hidden>Read</span>
                  </div>
                  <h3 class="strip-title">{html.escape(ep['title'])}</h3>
                  <p class="strip-sub">{html.escape(ep['subtitle'])}</p>
                  <div class="strip-cast-line">{html.escape(cast_text)}</div>
                </div>
              </a>
            </article>
            """


def _select_en_recommended(episodes: list[dict[str, Any]], current_idx: int, limit: int = 3) -> list[dict[str, Any]]:
    pool = [ep for idx, ep in enumerate(episodes) if idx != current_idx]
    pool.reverse()
    return pool[:limit]


def _render_en_index(
    en_episodes: list[dict[str, Any]],
    cast_payload: list[dict[str, Any]],
    *,
    base_url: str,
    hero_dice_rel: str,
    hero_pala_rel: str,
    hero_mage_rel: str,
    hero_warlock_rel: str,
    og_rel_from_site: str,
    en_css_qs: str,
    en_js_qs: str,
    ads_head: str = "",
    ad_slot_html: str = "",
) -> str:
    newest_first = list(reversed(en_episodes))
    latest = newest_first[0] if newest_first else None
    latest_href = f"episodes/{html.escape(latest['episode_id'])}.html" if latest else "index.html"
    ep_ids = {ep["episode_id"] for ep in en_episodes}
    dice_href = "episodes/en007.html" if "en007" in ep_ids else latest_href
    pala_href = "episodes/en012.html" if "en012" in ep_ids else latest_href
    mage_href = "episodes/en010.html" if "en010" in ep_ids else latest_href
    warlock_href = "episodes/en011.html" if "en011" in ep_ids else latest_href

    page_title = EN_SITE_NAME
    social_meta = _en_social_meta(
        title=page_title,
        description=EN_SITE_DESCRIPTION,
        og_type="website",
        en_path_from_site_root="en/",
        image_rel_from_site_root=og_rel_from_site,
        base_url=base_url,
        root_to_site="../",
    )

    cast_tabs = [
        '<button type="button" class="cast-tab is-active" data-cast="" aria-pressed="true">All</button>'
    ]
    for c in cast_payload:
        cast_tabs.append(
            f'<button type="button" class="cast-tab" data-cast="{html.escape(c["name"])}" aria-pressed="false">'
            f'{html.escape(c["name"])}</button>'
        )

    cards_html = "".join(
        _en_episode_card(ep, root_to_en="", include_filter_attrs=True)
        for ep in newest_first
    )

    embedded = _safe_json({
        "episodes": [
            {"episode_id": ep["episode_id"], "episode_number": ep["episode_number"], "title": ep["title"]}
            for ep in en_episodes
        ],
        "rootPrefix": "",
        "currentEpisodeId": "",
    })

    return f"""<!DOCTYPE html>
<html lang="en" data-type="product">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{html.escape(page_title)}</title>
{social_meta}
{_en_head_assets("../", "", en_css_qs, ads_head=ads_head)}
</head>
<body data-page="home">
  {_en_nav("home", "")}

  <main id="main-content" class="en-main">
    <section class="en-hero" data-enter>
      <div class="wrap hero-split">
        <div class="hero-copy">
          <p class="hero-meta-line">{len(en_episodes)} strips · {X_HANDLE}</p>
          <h1 class="hero-h1">{EN_SITE_NAME}</h1>
          <div class="btn-row">
            <a class="btn btn-primary" href="{latest_href}">Read latest strip</a>
            <a class="btn btn-secondary" href="{X_PROFILE_URL}" target="_blank" rel="noopener noreferrer">Follow {X_HANDLE}</a>
          </div>
        </div>
        <div class="hero-manga-spread">
          <a class="manga-panel manga-panel--tall" href="{dice_href}" aria-label="Read Tank Tax on Green Loot">
            <img src="{html.escape(hero_dice_rel)}" alt="Tauren Druid lifting a golden loot dice over a green loot pouch" width="760" height="620" loading="eager" decoding="async" fetchpriority="high">
          </a>
          <a class="manga-panel manga-panel--wide" href="{pala_href}" aria-label="Read Newbie Tank Pep Talk">
            <img src="{html.escape(hero_pala_rel)}" alt="Smiling Undead Paladin chibi portrait with golden sparkles" width="900" height="500" loading="eager" decoding="async">
          </a>
          <a class="manga-panel manga-panel--bust manga-panel--mobile-hide" href="{mage_href}" aria-label="Read Six Stacks of Mage Water">
            <img src="{html.escape(hero_mage_rel)}" alt="Out-of-mana Skyborne Mage buried behind conjured water flasks" width="460" height="440" loading="eager" decoding="async">
          </a>
          <a class="manga-panel manga-panel--bust manga-panel--mobile-hide" href="{warlock_href}" aria-label="Read Reset Your Damage Meter">
            <img src="{html.escape(hero_warlock_rel)}" alt="Ghost-pale Human Warlock and sweating Voidwalker reaction panel" width="460" height="440" loading="eager" decoding="async">
          </a>
        </div>
      </div>
    </section>

    <section class="en-section" id="strips" aria-label="Comic strip archive">
      <div class="wrap">
        <div class="section-bar">
          <div>
            <h2 class="section-h2">All comic strips</h2>
            <p class="section-sub" id="resultCountMeta">{len(en_episodes)} of {len(en_episodes)} strips</p>
          </div>
          <div class="archive-controls">
            <input type="search" id="searchInput" class="en-input" placeholder="Search title or class" aria-label="Search comic strips" autocomplete="off">
            <select id="sortSelect" class="en-select" aria-label="Sort comic strips">
              <option value="newest">Newest first</option>
              <option value="oldest">Oldest first</option>
            </select>
          </div>
        </div>

        <div class="cast-tabs" id="castFilterBar" role="group" aria-label="Filter by character">
          {''.join(cast_tabs)}
        </div>

        <div class="strip-grid" id="episodeGrid">
          {cards_html}
        </div>

        <div id="emptyState" class="empty-state" hidden>
          <p>No strips match that search or character filter.</p>
          <button type="button" id="resetFiltersBtn" class="btn btn-secondary">Reset filters</button>
        </div>
        {ad_slot_html}
      </div>
    </section>
  </main>

  {_en_footer(len(en_episodes), "", root_to_site="../", page_kind="index")}

  <script>window.__SLOPWOW_EN__ = {embedded};</script>
  <script src="assets/en_app.js{en_js_qs}"></script>
</body>
</html>
"""


def _render_en_episode_reader(
    en_episodes: list[dict[str, Any]],
    current_ep: dict[str, Any] | None,
    *,
    root_to_en: str,
    root_to_site: str,
    base_url: str,
    og_fallback_from_site: str,
    en_css_qs: str,
    en_js_qs: str,
    sibling_episode_urls: Mapping[str, str] | None = None,
    ads_head: str = "",
    ad_slot_html: str = "",
) -> str:
    if not current_ep:
        return ""
    idx = next(
        (i for i, e in enumerate(en_episodes) if e["episode_id"] == current_ep["episode_id"]),
        len(en_episodes) - 1,
    )
    prev_ep = en_episodes[idx - 1] if idx > 0 else None
    next_ep = en_episodes[idx + 1] if idx < len(en_episodes) - 1 else None
    recs = _select_en_recommended(en_episodes, idx, limit=3)

    page_title = f"EP.{current_ep['episode_number']:02d} {current_ep['title']} | {EN_SITE_NAME}"
    og_img_from_site = f"en/{current_ep['thumb_image'].split('?', 1)[0]}"
    en_path_from_site = f"en/episodes/{current_ep['episode_id']}.html"
    clean_base = (base_url or "").strip().rstrip("/")
    share_url = f"{clean_base}/{en_path_from_site}" if clean_base else en_path_from_site

    tweet_text = f"EP.{current_ep['episode_number']:02d}: {current_ep['title']} via {X_HANDLE} #WorldOfWarcraft #WoWClassic #Webcomic"
    x_intent_url = (
        "https://twitter.com/intent/tweet?text="
        + quote(tweet_text, safe="")
        + "&url="
        + quote(share_url, safe="")
    )

    social_meta = _en_social_meta(
        title=page_title,
        description=current_ep["subtitle"],
        og_type="article",
        en_path_from_site_root=en_path_from_site,
        image_rel_from_site_root=og_img_from_site or og_fallback_from_site,
        base_url=base_url,
        root_to_site=root_to_site,
        page_kind="episode",
        sibling_episode_urls=sibling_episode_urls,
    )

    cast_links_html = "".join(
        f'<a href="{root_to_en}cast.html#{html.escape(ch["id"])}">{html.escape(ch["name"])}</a>'
        for ch in current_ep["cast_chips"]
    )
    pages_html = "".join(
        f'<figure class="reader-page-item">'
        f'<img src="{root_to_en}{html.escape(p_rel)}" alt="EP.{current_ep["episode_number"]:02d} Page {p_idx}" class="reader-page-img" loading="lazy" decoding="async"></figure>'
        for p_idx, p_rel in enumerate(current_ep["page_images"], start=1)
    )

    jump_options = "".join(
        f'<option value="{html.escape(e["episode_id"])}"'
        f'{" selected" if e["episode_id"] == current_ep["episode_id"] else ""}>'
        f'EP.{e["episode_number"]:02d} {html.escape(e["title"])}</option>'
        for e in reversed(en_episodes)
    )

    def _pager_card(target: dict[str, Any] | None, is_next: bool) -> str:
        if not target:
            if is_next:
                return '<div class="pager-card pager-next is-disabled"><div><span class="pager-dir">Next strip</span><span class="pager-title">Latest episode reached</span></div></div>'
            return '<div class="pager-card is-disabled"><div><span class="pager-dir">Previous strip</span><span class="pager-title">Episode 01</span></div></div>'
        href = f"{root_to_en}episodes/{html.escape(target['episode_id'])}.html"
        thumb = f'<img src="{root_to_en}{html.escape(target["thumb_image"])}" alt="EP.{target["episode_number"]:02d}" class="pager-thumb" width="88" height="66" loading="lazy">'
        if is_next:
            return (
                f'<a class="pager-card pager-next" href="{href}">'
                f'<div><span class="pager-dir">Next strip</span>'
                f'<span class="pager-title">EP.{target["episode_number"]:02d} {html.escape(target["title"])}</span></div>'
                f"{thumb}</a>"
            )
        return (
            f'<a class="pager-card" href="{href}">'
            f"{thumb}"
            f'<div><span class="pager-dir">Previous strip</span>'
            f'<span class="pager-title">EP.{target["episode_number"]:02d} {html.escape(target["title"])}</span></div>'
            f"</a>"
        )

    rec_cards_html = "".join(
        _en_episode_card(r, root_to_en=root_to_en, include_filter_attrs=False)
        for r in recs
    )

    embedded = _safe_json({
        "episodes": [
            {"episode_id": e["episode_id"], "episode_number": e["episode_number"], "title": e["title"]}
            for e in en_episodes
        ],
        "rootPrefix": root_to_en,
        "currentEpisodeId": current_ep["episode_id"],
    })

    return f"""<!DOCTYPE html>
<html lang="en" data-type="product">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{html.escape(page_title)}</title>
{social_meta}
{_en_head_assets(root_to_site, root_to_en, en_css_qs, ads_head=ads_head)}
</head>
<body data-page="episode">
  <div class="read-progress" aria-hidden="true"><div class="read-progress-bar" id="readProgressBar"></div></div>
  {_en_nav("episode", root_to_en, root_to_site=root_to_site, sibling_episode_urls=sibling_episode_urls)}

  <main id="main-content" class="en-main">
    <div class="reader-wrap">
      <div class="reader-bar">
        <a class="text-link" href="{root_to_en}index.html">All strips</a>
        <div class="reader-tools">
          <div class="seg-toggle" role="group" aria-label="Reading mode">
            <button type="button" class="mode-btn is-active" data-mode="full" aria-pressed="true">Full strip</button>
            <button type="button" class="mode-btn" data-mode="pages" aria-pressed="false">By page</button>
          </div>
          <select id="epJumpSelect" class="en-select" aria-label="Jump to strip">{jump_options}</select>
          <button type="button" class="btn btn-secondary js-share-url" data-share-url="{html.escape(share_url)}">Copy link</button>
        </div>
      </div>

      <header class="reader-head" data-enter>
        <p class="reader-kicker">EP.{current_ep['episode_number']:02d} · {html.escape(current_ep['date_short'])} · {current_ep['cut_count']} panels</p>
        <h1 class="reader-h1">{html.escape(current_ep['title'])}</h1>
        <p class="reader-lead">{html.escape(current_ep['subtitle'])}</p>
        <div class="reader-head-row">
          <div class="cast-inline-links">{cast_links_html}</div>
          <a class="btn btn-secondary" href="{html.escape(x_intent_url)}" target="_blank" rel="noopener noreferrer">Share on X</a>
        </div>
      </header>

      <section class="comic-stage" aria-label="Comic strip">
        <div id="readerFullView">
          <img src="{root_to_en}{html.escape(current_ep['full_image'])}" alt="EP.{current_ep['episode_number']:02d} {html.escape(current_ep['title'])} comic strip" class="reader-full-img" width="900" loading="eager" decoding="async" fetchpriority="high">
        </div>
        <div id="readerPagesView" class="reader-pages-view" hidden>
          {pages_html}
        </div>
      </section>

      <section class="reader-action-bar" aria-label="Share and follow">
        <p class="reader-action-copy">Follow {X_HANDLE} on X for new strips.</p>
        <div class="btn-row">
          <a class="btn btn-primary" href="{html.escape(x_intent_url)}" target="_blank" rel="noopener noreferrer">Share on X</a>
          <button type="button" id="shareCopyBtn" class="btn btn-secondary js-share-url" data-share-url="{html.escape(share_url)}">Copy link</button>
          <button type="button" id="bottomRandomBtn" class="btn btn-secondary js-random-ep">Random strip</button>
        </div>
      </section>

      {render_episode_notes_html("en", title=current_ep["title"], subtitle=current_ep["subtitle"], cast_names=current_ep["cast_used"], cut_count=current_ep["cut_count"])}
      {ad_slot_html}

      <nav class="pager-grid" aria-label="Episode navigation">
        {_pager_card(prev_ep, False)}
        {_pager_card(next_ep, True)}
      </nav>

      <section class="recommend-block" aria-label="More strips">
        <div class="section-bar">
          <div>
            <h2 class="section-h2">More strips</h2>
          </div>
          <a class="text-link" href="{root_to_en}index.html">View all strips</a>
        </div>
        <div class="strip-grid">
          {rec_cards_html}
        </div>
      </section>
    </div>
  </main>

  {_en_footer(len(en_episodes), root_to_en, root_to_site=root_to_site, page_kind="episode", sibling_episode_urls=sibling_episode_urls)}

  <script>window.__SLOPWOW_EN__ = {embedded};</script>
  <script src="{root_to_en}assets/en_app.js{en_js_qs}"></script>
</body>
</html>
"""


def _render_en_cast(
    cast_payload: list[dict[str, Any]],
    en_episodes: list[dict[str, Any]],
    *,
    base_url: str,
    og_rel_from_site: str,
    en_css_qs: str,
    en_js_qs: str,
    ads_head: str = "",
    ad_slot_html: str = "",
) -> str:
    page_title = f"Cast | {EN_SITE_NAME}"
    social_meta = _en_social_meta(
        title=page_title,
        description="Meet all nine original chibi adventurers and two companions of SlopWowToon.",
        og_type="website",
        en_path_from_site_root="en/cast.html",
        image_rel_from_site_root=og_rel_from_site,
        base_url=base_url,
        root_to_site="../",
        page_kind="cast",
    )

    cards: list[str] = []
    for idx, c in enumerate(cast_payload, start=1):
        appearances = [ep for ep in en_episodes if c["name"] in ep["cast_used"]]
        avatar_html = (
            f'<img src="../{html.escape(c["portrait"])}" alt="{html.escape(c["name"])} portrait" class="cast-portrait" width="84" height="84" loading="lazy">'
            if c.get("portrait")
            else ""
        )
        turnaround_html = ""
        if c.get("turnaround"):
            t_src = f"../{html.escape(c['turnaround'])}"
            turnaround_html = (
                f'<button type="button" class="sheet-btn" data-lightbox-src="{t_src}" '
                f'aria-label="Zoom {html.escape(c["name"])} three-view turnaround">'
                f'<img src="{t_src}" alt="{html.escape(c["name"])} three-view character turnaround" loading="lazy">'
                f"</button>"
            )
        comp_html = ""
        if c.get("companion_name") and c.get("companion_turnaround"):
            ct_src = f"../{html.escape(c['companion_turnaround'])}"
            cn = html.escape(c["companion_name"])
            comp_html = (
                f'<p class="cast-code">Companion: {cn}</p>'
                f'<button type="button" class="sheet-btn" data-lightbox-src="{ct_src}" '
                f'aria-label="Zoom {cn} companion turnaround">'
                f'<img src="{ct_src}" alt="{cn} companion turnaround" loading="lazy">'
                f"</button>"
            )

        cards.append(
            f"""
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
                <span class="cast-count">{len(appearances)} {"strip" if len(appearances) == 1 else "strips"}</span>
                <a class="text-link" href="index.html?cast={quote(c['name'], safe='')}">Filter strips</a>
              </div>
            </article>
            """
        )

    embedded = _safe_json({
        "episodes": [
            {"episode_id": e["episode_id"], "episode_number": e["episode_number"], "title": e["title"]}
            for e in en_episodes
        ],
        "rootPrefix": "",
        "currentEpisodeId": "",
    })

    return f"""<!DOCTYPE html>
<html lang="en" data-type="product">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{html.escape(page_title)}</title>
{social_meta}
{_en_head_assets("../", "", en_css_qs, ads_head=ads_head)}
</head>
<body data-page="cast">
  {_en_nav("cast", "")}

  <main id="main-content" class="en-main">
    <section class="cast-head" data-enter>
      <div class="wrap">
        <p class="hero-meta-line">9 adventurers · 2 companions</p>
        <h1 class="hero-h1">Meet the chibi cast.</h1>
        <p class="hero-lead">
          Nine characters across Horde, Alliance, and Skyborne, plus Baby Bear and Voidwalker.
          Select any character sheet to inspect the full turnaround.
        </p>
      </div>
    </section>

    <section class="en-section" aria-label="Character directory">
      <div class="wrap">
        <div class="section-bar">
          <div>
            <h2 class="section-h2">Character profiles</h2>
            <p class="section-sub" id="castCountMeta">9 characters</p>
          </div>
          <div class="cast-tabs" id="castFactionFilter" role="group" aria-label="Filter by faction" style="border:0;padding:0;margin:0;">
            <button type="button" class="cast-tab is-active" data-faction="" aria-pressed="true">All</button>
            <button type="button" class="cast-tab" data-faction="Horde" aria-pressed="false">Horde</button>
            <button type="button" class="cast-tab" data-faction="Alliance" aria-pressed="false">Alliance</button>
            <button type="button" class="cast-tab" data-faction="Neutral-Skyborne" aria-pressed="false">Skyborne</button>
          </div>
        </div>

        <div class="cast-grid" id="castGrid">
          {''.join(cards)}
        </div>
      </div>
    </section>
  </main>

  <div id="lightbox" class="lightbox" hidden aria-modal="true" role="dialog" aria-label="Character turnaround zoom">
    <button type="button" id="lightboxClose" class="lightbox-close" aria-label="Close">×</button>
    <div class="lightbox-inner">
      <img id="lightboxImg" alt="Turnaround preview">
    </div>
  </div>

  {_en_footer(len(en_episodes), "", root_to_site="../", page_kind="cast")}

  <script>window.__SLOPWOW_EN__ = {embedded};</script>
  <script src="assets/en_app.js{en_js_qs}"></script>
</body>
</html>
"""


def build_en_static_site(
    en_episodes_json: Path,
    site_dir: Path,
    assets_dir: Path,
    *,
    portraits: Mapping[str, str],
    turnarounds: Mapping[str, str],
    companion_turnarounds: Mapping[str, str],
    archive_base_url: str = DEFAULT_ARCHIVE_BASE_URL,
    main_css_qs: str = "",
    reaction_pack_data: Mapping[str, Any] | None = None,
) -> list[str]:
    """Build the standalone English web archive under `site_dir / 'en'`."""
    en_episodes_json = Path(en_episodes_json)
    if not en_episodes_json.exists():
        return []

    records = load_en_episodes(en_episodes_json)
    if not records:
        return []

    site_dir = Path(site_dir)
    assets_dir = Path(assets_dir)
    clean_base = (archive_base_url or "").strip().rstrip("/")
    canonical_base = clean_base or DEFAULT_ARCHIVE_BASE_URL

    en_root = site_dir / "en"
    en_assets_dir = en_root / "assets"
    en_ep_assets_dir = en_assets_dir / "episodes"
    en_branding_dir = en_assets_dir / "branding"
    en_showcase_dir = en_assets_dir / "showcase"
    en_ep_html_dir = en_root / "episodes"
    en_data_dir = en_root / "data"

    for d in (
        en_root,
        en_assets_dir,
        en_ep_assets_dir,
        en_branding_dir,
        en_showcase_dir,
        en_ep_html_dir,
        en_data_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)

    # Sync tight-cropped iconic comic cuts for the hero 4-panel manga spread
    x_branding_src = assets_dir / "x_branding"
    hero_dice_rel = ""
    hero_pala_rel = ""
    hero_mage_rel = ""
    hero_warlock_rel = ""

    for src_candidates, dst_name, attr_slot in (
        ((x_branding_src / "showcase_dice.jpg", assets_dir / "style_master_ep025.jpg"), "hero_dice.jpg", "dice"),
        ((x_branding_src / "showcase_paladin.jpg", assets_dir / "style_master_ep077.jpg"), "hero_paladin.jpg", "pala"),
        ((x_branding_src / "showcase_mage.png",), "hero_mage.png", "mage"),
        ((x_branding_src / "showcase_warlock.png",), "hero_warlock.png", "warlock"),
    ):
        chosen = next((p for p in src_candidates if p.exists()), None)
        if chosen is not None:
            dst = en_showcase_dir / dst_name
            _copy_if_diff(chosen, dst)
            rel_val = f"assets/showcase/{dst_name}{_hash_qs(dst)}"
            if attr_slot == "dice":
                hero_dice_rel = rel_val
            elif attr_slot == "pala":
                hero_pala_rel = rel_val
            elif attr_slot == "mage":
                hero_mage_rel = rel_val
            elif attr_slot == "warlock":
                hero_warlock_rel = rel_val

    (en_showcase_dir / "hero_orc.png").unlink(missing_ok=True)

    # Sync public-safe branding assets (header banner, avatars, OG card)
    og_rel_from_site = "assets/cast/cast_sheet_c.jpg"
    if x_branding_src.exists():
        for fname in (
            "header_banner_1500x500.png",
            "profile_avatar_800x800.png",
            "profile_avatar_alt_dice_800x800.png",
            "og_card_1200x630.png",
        ):
            src_f = x_branding_src / fname
            if src_f.exists():
                _copy_if_diff(src_f, en_branding_dir / fname)
        if (en_branding_dir / "og_card_1200x630.png").exists():
            og_rel_from_site = "en/assets/branding/og_card_1200x630.png"

    # Clean legacy stylesheet and obsolete v1 branding files if left behind
    (en_assets_dir / "en_extra.css").unlink(missing_ok=True)
    (en_branding_dir / "profile_avatar_alt_mage_800x800.png").unlink(missing_ok=True)

    # Sync English episode media & clean orphan directories
    valid_ids = {r.episode_id for r in records}
    for stale_dir in en_ep_assets_dir.iterdir():
        if stale_dir.is_dir() and stale_dir.name not in valid_ids:
            shutil.rmtree(stale_dir, ignore_errors=True)

    project_root = en_episodes_json.parents[2]
    en_site_episodes: list[dict[str, Any]] = []
    ep_counts: dict[str, int] = {}

    for rec in records:
        dst_dir = en_ep_assets_dir / rec.episode_id
        dst_dir.mkdir(parents=True, exist_ok=True)
        expected_files: set[str] = set()

        full_src = project_root / rec.full_image_rel
        full_dst = dst_dir / "episode_full.jpg"
        if full_src.exists():
            _copy_if_diff(full_src, full_dst)
            expected_files.add(full_dst.name)

        thumb_src = project_root / rec.thumb_image_rel
        thumb_dst = dst_dir / "thumb.jpg"
        if thumb_src.exists():
            _copy_if_diff(thumb_src, thumb_dst)
            expected_files.add(thumb_dst.name)

        page_rels: list[str] = []
        for p_idx, p_rel in enumerate(rec.page_images_rel, start=1):
            p_src = project_root / p_rel
            if p_src.exists():
                p_name = f"page_{p_idx}{p_src.suffix.lower() or '.png'}"
                p_dst = dst_dir / p_name
                _copy_if_diff(p_src, p_dst)
                expected_files.add(p_name)
                page_rels.append(f"assets/episodes/{rec.episode_id}/{p_name}{_hash_qs(p_dst)}")

        for stale_f in dst_dir.iterdir():
            if stale_f.is_file() and stale_f.name not in expected_files:
                stale_f.unlink(missing_ok=True)

        cast_chips: list[dict[str, str]] = []
        norm_cast: list[str] = []
        for raw_c in rec.cast_used:
            member, prof = resolve_en_cast_profile(raw_c)
            cname = prof.name if prof else raw_c
            if cname not in norm_cast:
                norm_cast.append(cname)
                ep_counts[cname] = ep_counts.get(cname, 0) + 1
                cast_chips.append({
                    "id": prof.id if prof else "",
                    "name": cname,
                    "color": member.color_hex if member else "#141414",
                })

        en_site_episodes.append({
            "episode_id": rec.episode_id,
            "episode_number": rec.episode_number,
            "story_key": rec.story_key,
            "subreddit": rec.subreddit,
            "title": rec.title,
            "subtitle": rec.subtitle,
            "created_at": rec.created_at,
            "date_short": _format_en_date(rec.created_at),
            "cut_count": rec.cut_count,
            "cast_used": norm_cast,
            "cast_chips": cast_chips,
            "full_image": f"assets/episodes/{rec.episode_id}/episode_full.jpg{_hash_qs(full_dst)}",
            "thumb_image": f"assets/episodes/{rec.episode_id}/thumb.jpg{_hash_qs(thumb_dst)}",
            "page_images": page_rels,
            "x_hook": rec.x_hook,
            "canonical_url": f"{canonical_base}/en/episodes/{rec.episode_id}.html",
        })

    if not hero_dice_rel and en_site_episodes:
        hero_dice_rel = en_site_episodes[0]["thumb_image"]
    if not hero_pala_rel and en_site_episodes:
        hero_pala_rel = en_site_episodes[-1]["thumb_image"]
    if not hero_mage_rel:
        hero_mage_rel = hero_pala_rel
    if not hero_warlock_rel:
        hero_warlock_rel = hero_dice_rel

    cast_payload: list[dict[str, Any]] = []
    for member in CAST_BIBLE:
        prof = EN_CAST_PROFILES[member.id]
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

    from wow_sloptoon.global_editions import LANG_SWITCHER_CSS, build_story_key_map

    ads_cfg = load_ads_config(en_episodes_json.parents[1])
    ads_head = render_ads_head_tags(ads_cfg)
    ad_archive_html = render_ad_slot_html("archive_bottom", ads_cfg, label=POLICY_COPY["en"]["ad_label"])
    ad_reader_html = render_ad_slot_html("reader_bottom", ads_cfg, label=POLICY_COPY["en"]["ad_label"])

    story_key_map = build_story_key_map(en_episodes_json.parents[1])

    en_css_path = en_assets_dir / "en_style.css"
    en_js_path = en_assets_dir / "en_app.js"
    en_css_path.write_text(
        _EN_STYLE_CSS + "\n" + LANG_SWITCHER_CSS + "\n" + ADS_AND_POLICY_CSS + "\n" + REACTION_PACK_CSS,
        encoding="utf-8",
    )
    en_js_path.write_text(_EN_APP_JS, encoding="utf-8")
    en_css_qs = _hash_qs(en_css_path)
    en_js_qs = _hash_qs(en_js_path)

    (en_data_dir / "episodes.json").write_text(
        json.dumps(en_site_episodes, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    (en_root / "index.html").write_text(
        _render_en_index(
            en_site_episodes,
            cast_payload,
            base_url=clean_base,
            hero_dice_rel=hero_dice_rel,
            hero_pala_rel=hero_pala_rel,
            hero_mage_rel=hero_mage_rel,
            hero_warlock_rel=hero_warlock_rel,
            og_rel_from_site=og_rel_from_site,
            en_css_qs=en_css_qs,
            en_js_qs=en_js_qs,
            ads_head=ads_head,
            ad_slot_html=ad_archive_html,
        ),
        encoding="utf-8",
    )

    latest_en = en_site_episodes[-1]
    (en_root / "episode.html").write_text(
        _render_en_episode_reader(
            en_site_episodes,
            latest_en,
            root_to_en="",
            root_to_site="../",
            base_url=clean_base,
            og_fallback_from_site=og_rel_from_site,
            en_css_qs=en_css_qs,
            en_js_qs=en_js_qs,
            sibling_episode_urls=story_key_map.get(latest_en.get("story_key", ""), {}),
            ads_head=ads_head,
            ad_slot_html=ad_reader_html,
        ),
        encoding="utf-8",
    )

    valid_html = {f"{e['episode_id']}.html" for e in en_site_episodes}
    for stale_html in en_ep_html_dir.glob("*.html"):
        if stale_html.name not in valid_html:
            stale_html.unlink(missing_ok=True)

    for ep in en_site_episodes:
        (en_ep_html_dir / f"{ep['episode_id']}.html").write_text(
            _render_en_episode_reader(
                en_site_episodes,
                ep,
                root_to_en="../",
                root_to_site="../../",
                base_url=clean_base,
                og_fallback_from_site=og_rel_from_site,
                en_css_qs=en_css_qs,
                en_js_qs=en_js_qs,
                sibling_episode_urls=story_key_map.get(ep.get("story_key", ""), {}),
                ads_head=ads_head,
                ad_slot_html=ad_reader_html,
            ),
            encoding="utf-8",
        )

    (en_root / "cast.html").write_text(
        _render_en_cast(
            cast_payload,
            en_site_episodes,
            base_url=clean_base,
            og_rel_from_site=og_rel_from_site,
            en_css_qs=en_css_qs,
            en_js_qs=en_js_qs,
            ads_head=ads_head,
        ),
        encoding="utf-8",
    )

    policy_embedded = _safe_json({
        "episodes": [
            {"episode_id": e["episode_id"], "episode_number": e["episode_number"], "title": e["title"]}
            for e in en_site_episodes
        ],
        "rootPrefix": "",
        "currentEpisodeId": "",
    })
    for pkind in ("about", "privacy"):
        p_copy = POLICY_COPY["en"]
        p_title = p_copy["about_title"] if pkind == "about" else p_copy["privacy_title"]
        p_desc = p_copy["about_lead"] if pkind == "about" else p_copy["privacy_lead"]
        p_meta = _en_social_meta(
            title=f"{p_title} | {EN_SITE_NAME}",
            description=p_desc,
            og_type="website",
            en_path_from_site_root=f"en/{pkind}.html",
            image_rel_from_site_root=og_rel_from_site,
            base_url=clean_base,
            root_to_site="../",
            page_kind=pkind,
        )
        (en_root / f"{pkind}.html").write_text(
            render_policy_page_html(
                page_kind=pkind,
                html_lang="en",
                locale_code="en",
                site_name=EN_SITE_NAME,
                head_meta_html=p_meta,
                head_assets_html=_en_head_assets("../", "", en_css_qs, ads_head=ads_head),
                nav_html=_en_nav(pkind, "", root_to_site="../"),
                footer_html=_en_footer(len(en_site_episodes), "", root_to_site="../", page_kind=pkind),
                en_js_src=f"assets/en_app.js{en_js_qs}",
                embedded_json=policy_embedded,
            ),
            encoding="utf-8",
        )

    st_ui = STICKERS_UI["en"]
    st_meta = _en_social_meta(
        title=f"{st_ui['title']} | {EN_SITE_NAME}",
        description=st_ui["meta_desc"],
        og_type="website",
        en_path_from_site_root="en/stickers.html",
        image_rel_from_site_root=og_rel_from_site,
        base_url=clean_base,
        root_to_site="../",
        page_kind="stickers",
    )
    (en_root / "stickers.html").write_text(
        render_stickers_page_html(
            locale_code="en",
            html_lang="en",
            site_name=EN_SITE_NAME,
            ep_prefix="en",
            available_episode_numbers={int(e["episode_number"]) for e in en_site_episodes},
            pack_data=reaction_pack_data or {},
            head_meta_html=st_meta,
            head_assets_html=_en_head_assets("../", "", en_css_qs, ads_head=ads_head),
            nav_html=_en_nav("stickers", "", root_to_site="../"),
            footer_html=_en_footer(len(en_site_episodes), "", root_to_site="../", page_kind="stickers"),
            en_js_src=f"assets/en_app.js{en_js_qs}",
            embedded_json=policy_embedded,
            ad_slot_html=ad_archive_html,
        ),
        encoding="utf-8",
    )

    return [
        f"{canonical_base}/en/",
        f"{canonical_base}/en/stickers.html",
        f"{canonical_base}/en/cast.html",
        f"{canonical_base}/en/about.html",
        f"{canonical_base}/en/privacy.html",
        *(f"{canonical_base}/en/episodes/{e['episode_id']}.html" for e in en_site_episodes),
    ]
