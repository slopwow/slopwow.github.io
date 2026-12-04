"""Global English Original Edition (`SlopWowToon`) pipeline and static web archive builder.

Features:
- Lossless clean artwork extraction from existing `overlap_px == 0` composed pages via `audit.json`
- Original English comic composition (`lang="en"`, zero Korean gallery references or post IDs)
- Standalone pure-white (`#FFFFFF`) English static web archive at `site/en/` built for X (`@slopwowtoon`) discovery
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
from PIL import Image, ImageDraw, ImageFilter
from pydantic import BaseModel, ConfigDict, Field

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

EN_SITE_NAME = "SlopWowToon"
EN_SITE_TAGLINE = "Original Azeroth Chibi Comedy Strips"
EN_SITE_DESCRIPTION = (
    "Short, punchy 2.5-head chibi fantasy MMO comedy strips featuring 9 original Azeroth "
    "adventurers and 2 tiny companions. Pure white panels, zero filler, pure dungeon chaos."
)
EN_LEGAL_NOTICE = (
    "SlopWowToon is an unofficial fan-made original comedy webcomic series inspired by classic "
    "Azeroth adventures. All characters, scripts, and situations are original parody fan fiction "
    "and are not affiliated with or endorsed by Blizzard Entertainment."
)
X_HANDLE = "@slopwowtoon"
X_PROFILE_URL = "https://x.com/slopwowtoon"


class EnEpisodeRecord(BaseModel):
    """Archive index metadata for an original English episode (`data/en/episodes.json`)."""

    model_config = ConfigDict(extra="ignore")

    episode_id: str = Field(..., description="Zero-padded English episode ID such as 'en001'.")
    episode_number: int = Field(..., ge=1, description="Sequential English episode number.")
    title: str = Field(..., description="Original English strip title.")
    subtitle: str = Field(..., description="Short witty English tagline.")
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
        role_tag="Charge-First Tank",
        personality=(
            "Charges into every pull with boundless confidence, then immediately yells for heals "
            "the moment three extra packs show up."
        ),
        tags=("Tank", "Charge", "Rage", "Zero Chill"),
    ),
    "undead_paladin": EnCastProfile(
        id="undead_paladin",
        name="Undead Paladin",
        race="Undead",
        wow_class="Paladin",
        faction_label="Horde",
        role_tag="Deadpan Tired Tank",
        personality=(
            "Perpetually exhausted under a cozy skull cap, yet reliably holds aggro while "
            "delivering icy, brutally honest one-liners."
        ),
        tags=("Prot", "Deadpan", "Bubble", "Realist"),
    ),
    "gnome_rogue": EnCastProfile(
        id="gnome_rogue",
        name="Gnome Rogue",
        race="Gnome",
        wow_class="Rogue",
        faction_label="Alliance",
        role_tag="Chaos Gremlin Rogue",
        personality=(
            "Fast-talking prankster armed with shameless buff macros, questionable lockbox deals, "
            "and a hair-trigger Vanish key."
        ),
        tags=("Stealth", "Vanish", "Lockpicking", "Gremlin"),
    ),
    "dwarf_hunter": EnCastProfile(
        id="dwarf_hunter",
        name="Dwarf Hunter",
        race="Dwarf",
        wow_class="Hunter",
        faction_label="Alliance",
        role_tag="Laid-Back Wildcard",
        personality=(
            "Watches dungeon wipes from a comfortable distance, rolls Need with zero hesitation, "
            "and lets her baby bear handle the frontline."
        ),
        tags=("Ranged", "Feign Death", "Need Roll", "Pet Pull"),
        companion_name="Baby Bear",
        companion_desc="Chubby round brown bear cub wearing a green scarf.",
    ),
    "troll_shaman": EnCastProfile(
        id="troll_shaman",
        name="Troll Shaman",
        race="Troll",
        wow_class="Shaman",
        faction_label="Horde",
        role_tag="Hype Play-by-Play",
        personality=(
            "High-energy chatterbox who treats every dungeon disaster like live sports commentary "
            "and gets hopelessly hooked on flight-path minigames."
        ),
        tags=("Totems", "Hype", "Addons", "Loud"),
    ),
    "tauren_druid": EnCastProfile(
        id="tauren_druid",
        name="Tauren Druid",
        race="Tauren",
        wow_class="Druid",
        faction_label="Horde",
        role_tag="Soft-Hearted Healer",
        personality=(
            "Sweet, trusting nature-lover who gets scammed by rogues and goes OOM keeping "
            "reckless party members alive."
        ),
        tags=("Resto", "OOM", "Wholesome", "Easily Tricked"),
    ),
    "nightelf_priest": EnCastProfile(
        id="nightelf_priest",
        name="Night Elf Priest",
        race="Night Elf",
        wow_class="Priest",
        faction_label="Alliance",
        role_tag="Smiling Menace Healer",
        personality=(
            "Polite and patient while mana lasts—cross her line once and she smiles sweetly "
            "while deciding who does not get healed."
        ),
        tags=("Healer", "Mana", "Mind Control", "Polite Threat"),
    ),
    "human_warlock": EnCastProfile(
        id="human_warlock",
        name="Human Warlock",
        race="Human",
        wow_class="Warlock",
        faction_label="Alliance",
        role_tag="Earnest Goth Caster",
        personality=(
            "Takes dark magic dead seriously, spends Soul Shards summoning the whole party, "
            "and travels everywhere with her round starry Voidwalker."
        ),
        tags=("Summons", "Soul Shards", "Demo", "Goth"),
        companion_name="Voidwalker",
        companion_desc="Squishy starry purple shadow buddy with tiny gold bracers.",
    ),
    "skyborne_mage": EnCastProfile(
        id="skyborne_mage",
        name="Skyborne Mage",
        race="Skyborne",
        wow_class="Mage",
        faction_label="Skyborne",
        role_tag="Vending Machine Mage",
        personality=(
            "Just wants a quiet morning stroll in peace, only to be ambushed for Arcane Intellect "
            "and free conjured water every five steps."
        ),
        tags=("Arcane", "Portals", "Free Water", "Sheep"),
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
    """Erase 8-connected speech bubble outlines, tails, and enclosed text using `scipy.ndimage`.

    Because `overlap_px == 0` and `min_clearance_px >= 5.0`, a 1px dilation merges diagonal
    1px tail tips without ever touching character art.
    """
    from scipy import ndimage

    h, w, _ = arr.shape
    non_white = np.any(arr < 246, axis=2)
    struct8 = np.ones((3, 3), dtype=bool)
    conn = ndimage.binary_dilation(non_white, structure=struct8)
    labels, n_feat = ndimage.label(conn, structure=struct8)
    if n_feat == 0:
        return arr

    # Build strict outside-art mask (expanded 2px beyond recorded art_bbox)
    outside_art = np.ones((h, w), dtype=bool)
    if art_bbox and len(art_bbox) == 4:
        ax0, ay0, ax1, ay1 = [int(v) for v in art_bbox]
        outside_art[
            max(0, ay0 - 2) : min(h, ay1 + 3),
            max(0, ax0 - 2) : min(w, ax1 + 3),
        ] = False

    sat = arr.max(axis=2).astype(np.int16) - arr.min(axis=2).astype(np.int16)
    dark_neutral = (arr.max(axis=2) < 120) & (sat <= 20)

    # Collect every label ID that belongs to the speech bubble outline or text outside art_bbox
    bubble_labels: set[int] = set()
    if bubble_center and len(bubble_center) == 2:
        bx = int(np.clip(round(float(bubble_center[0])), 2, w - 3))
        by = int(np.clip(round(float(bubble_center[1])), 2, h - 3))
        for y in range(2, min(h, by + 2)):
            if dark_neutral[y, bx] and labels[y, bx] > 0:
                bubble_labels.add(int(labels[y, bx]))
                break

    # Any component with dark neutral pixels strictly outside art_bbox is bubble/text/tail
    outside_dark_labels = np.unique(labels[dark_neutral & outside_art])
    for lbl in outside_dark_labels:
        if lbl > 0:
            bubble_labels.add(int(lbl))

    if not bubble_labels:
        return arr

    erase_mask = np.zeros((h, w), dtype=bool)
    for lbl in bubble_labels:
        comp = labels == lbl
        # Safety check: never erase a large colorful character component
        comp_ink = comp & non_white
        if int(comp_ink.sum()) == 0:
            continue
        colorful_ratio = float((sat[comp_ink] > 28).mean())
        if colorful_ratio > 0.15:
            continue
        # Fill enclosed interior of closed bubble outlines to wipe all letters inside
        filled = ndimage.binary_fill_holes(comp)
        erase_mask |= filled

    # Dilate by 1px to clean anti-aliased fringe while staying safely clear of character art
    erase_mask = ndimage.binary_dilation(erase_mask, structure=struct8)
    out = arr.copy()
    out[erase_mask] = 255
    return out


def extract_clean_cuts_from_episode(
    ep_dir: Path,
    out_dir: Path,
) -> dict[int, Path]:
    """Losslessly recover clean text-free artwork cuts from an existing episode's `page_*.png`.

    Requires `audit.json` with `total_overlap_px == 0` and `total_tooltip_overlap_px == 0`.
    Returns `{cut_index: extracted_png_path}`.
    """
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
                raise FileNotFoundError(f"Missing {page_path}")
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

        # Erase the 3.5px black box frame border on boxed panels
        if slot in ("bottom", "epilogue_box"):
            b = 5
            arr[:b, :, :] = 255
            arr[sh - b :, :, :] = 255
            arr[:, :b, :] = 255
            arr[:, sw - b :, :] = 255

        # Erase tooltip rectangle if present
        tt_bbox = cut_audit.get("tooltip_bbox")
        if tt_bbox and len(tt_bbox) == 4:
            tx0, ty0, tx1, ty1 = [int(v) for v in tt_bbox]
            arr[max(0, ty0 - 5) : min(sh, ty1 + 6), max(0, tx0 - 5) : min(sw, tx1 + 6), :] = 255

        # Erase speech bubble + tail + enclosed text cleanly via 8-connected components
        if not wordless:
            art_bbox = cut_audit.get("art_bbox")
            bub_center = cut_audit.get("bubble_center")
            arr = _erase_speech_bubbles_scipy(arr, art_bbox, bub_center)

            # Final hard safety clip: anything completely outside art_bbox (+4px margin) -> white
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
    """Persist sorted `EnEpisodeRecord` list to `data/en/episodes.json`."""
    ordered = sorted(records, key=lambda r: (r.episode_number, r.episode_id))
    en_episodes_json.parent.mkdir(parents=True, exist_ok=True)
    payload = [r.model_dump(mode="json") for r in ordered]
    en_episodes_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def compose_en_episode(
    script: EpisodeScript,
    raw_cut_paths: Mapping[int, Path | str],
    output_dir: Path,
    *,
    episode_id: str,
    created_at: str,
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
        title=script.source_title,
        subtitle=script.subtitle,
        created_at=created_at,
        cut_count=len(script.cuts),
        cast_used=cast_en,
        full_image_rel=_rel(result.full_image_path),
        thumb_image_rel=_rel(result.thumb_path),
        page_images_rel=[_rel(p) for p in result.page_paths],
        x_hook=x_hook or f"EP.{script.episode_number}: {script.title if hasattr(script, 'title') else script.source_title}",
    )
    (out_dir / "record.json").write_text(
        json.dumps(record.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return record, result


# ---------------------------------------------------------------------------
# Standalone English Static Web Archive Builder (`site/en/`)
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


_EN_BRAND_SVG = (
    '<svg class="brand-mark" width="28" height="28" viewBox="0 0 64 64" fill="none" aria-hidden="true">'
    '<rect width="64" height="64" rx="16" fill="#111318"/>'
    '<rect x="11" y="13" width="42" height="17" rx="5" fill="#ffffff"/>'
    '<rect x="11" y="34" width="24" height="17" rx="4" fill="#ffffff"/>'
    '<rect x="39" y="34" width="14" height="17" rx="4" fill="#0ea5e9"/>'
    "</svg>"
)

_EN_EXTRA_CSS = """/* SlopWowToon English Edition Enhancements */
.nav-x-cta {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 14px;
  border-radius: 999px;
  background: #111318;
  color: #ffffff !important;
  font-size: 0.84rem;
  font-weight: 700;
  text-decoration: none;
  letter-spacing: -0.01em;
  transition: transform 0.16s ease, background 0.16s ease;
}
.nav-x-cta:hover {
  background: #0ea5e9;
  transform: translateY(-1px);
}
.x-promo-banner {
  margin: 24px 0 32px;
  border: 1.5px solid #e5e7eb;
  border-radius: 20px;
  background: linear-gradient(135deg, #ffffff 0%, #f0f9ff 100%);
  padding: 20px 24px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.x-promo-left {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
  flex: 1 1 320px;
}
.x-promo-avatar {
  width: 64px;
  height: 64px;
  border-radius: 50%;
  border: 2.5px solid #111318;
  object-fit: cover;
  flex-shrink: 0;
  background: #e0f2fe;
}
.x-promo-kicker {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: #0284c7;
  text-transform: uppercase;
  margin-bottom: 4px;
}
.x-promo-title {
  margin: 0 0 4px;
  font-size: 1.12rem;
  font-weight: 800;
  color: #111318;
}
.x-promo-sub {
  margin: 0;
  font-size: 0.9rem;
  color: #525866;
}
.x-promo-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.btn-x-follow {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 11px 20px;
  border-radius: 999px;
  background: #111318;
  color: #ffffff;
  font-weight: 800;
  font-size: 0.9rem;
  text-decoration: none;
  border: none;
  cursor: pointer;
  transition: transform 0.16s ease, background 0.16s ease;
}
.btn-x-follow:hover {
  background: #0ea5e9;
  transform: translateY(-1px);
}
.btn-x-share {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 9px 15px;
  border-radius: 999px;
  background: #111318;
  color: #ffffff;
  font-weight: 700;
  font-size: 0.86rem;
  text-decoration: none;
  border: 1.5px solid #111318;
  transition: transform 0.15s ease, background 0.15s ease;
}
.btn-x-share:hover {
  background: #0ea5e9;
  border-color: #0ea5e9;
  transform: translateY(-1px);
}
.en-banner-showcase {
  margin: 0 0 28px;
  border-radius: 20px;
  overflow: hidden;
  border: 1.5px solid #e5e7eb;
  background: #ffffff;
}
.en-banner-showcase img {
  display: block;
  width: 100%;
  height: auto;
}
"""

_EN_APP_JS = r"""(function () {
  "use strict";

  var DATA = window.__SLOPWOW_EN__ || { episodes: [], rootPrefix: "", currentEpisodeId: "" };
  var READ_KEY = "slopwow_en_read_v1";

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
    (rootEl || document).querySelectorAll(".ep-card[data-id], .recommend-card[data-id]").forEach(function (card) {
      var id = card.getAttribute("data-id");
      var mark = card.querySelector(".ep-read-mark");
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
    }, 2400);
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

    var cards = Array.prototype.slice.call(grid.querySelectorAll(".ep-card"));
    var activeCast = "";
    var params = new URLSearchParams(window.location.search);
    if (params.get("cast")) activeCast = params.get("cast");

    function updateFilterChips() {
      if (!castBar) return;
      castBar.querySelectorAll(".filter-chip").forEach(function (btn) {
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
        resultMeta.textContent = "Showing " + visible + " of " + cards.length + " original strips";
      }
      if (emptyState) emptyState.hidden = visible > 0;
    }

    if (castBar) {
      castBar.addEventListener("click", function (ev) {
        var btn = ev.target.closest(".filter-chip");
        if (!btn) return;
        activeCast = btn.getAttribute("data-cast") || "";
        updateFilterChips();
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
        updateFilterChips();
        applyFilters();
      });
    }

    updateFilterChips();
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
          showToast("Link copied! " + url);
          btn.textContent = "✓ Copied";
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
        var btn = ev.target.closest(".filter-chip");
        if (!btn) return;
        var faction = btn.getAttribute("data-faction") || "";
        factionFilter.querySelectorAll(".filter-chip").forEach(function (b) {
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
            ? "Showing " + visible + " characters in this faction (" + cards.length + " total)"
            : defaultMeta;
        }
      });
    }

    var lightbox = document.getElementById("lightbox");
    var lightboxImg = document.getElementById("lightboxImg");
    var lightboxCaption = document.getElementById("lightboxCaption");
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
          if (lightboxCaption) lightboxCaption.textContent = img ? img.alt : "";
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

  function initBackToTop() {
    var btn = document.getElementById("backToTopBtn");
    if (!btn) return;
    var toggle = function () { btn.hidden = window.scrollY < 420; };
    window.addEventListener("scroll", toggle, { passive: true });
    btn.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    toggle();
  }

  document.addEventListener("DOMContentLoaded", function () {
    var page = document.body.getAttribute("data-page");
    if (page === "home") initHomePage();
    if (page === "episode") initEpisodePage();
    if (page === "cast") initCastPage();
    initRandomButtons();
    initBackToTop();
  });
})();
"""


def _en_head_assets(root_to_site: str, root_to_en: str, main_css_qs: str, en_css_qs: str) -> str:
    return "\n".join([
        '  <meta name="theme-color" content="#ffffff">',
        f'  <link rel="icon" href="{root_to_site}assets/favicon.svg" type="image/svg+xml">',
        '  <link rel="preconnect" href="https://fonts.googleapis.com">',
        '  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
        '  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@500;600;700;800&family=IBM+Plex+Mono:wght@500;600&display=swap">',
        f'  <link rel="stylesheet" href="{root_to_site}assets/style.css{main_css_qs}">',
        f'  <link rel="stylesheet" href="{root_to_en}assets/en_extra.css{en_css_qs}">',
    ])


def _en_social_meta(
    *,
    title: str,
    description: str,
    og_type: str,
    en_path_from_site_root: str,
    image_rel_from_site_root: str,
    base_url: str,
    root_to_site: str,
) -> str:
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
        f'  <meta property="og:locale" content="en_US">',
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
    return "\n".join(lines)


def _en_nav(active: str, root_to_en: str = "") -> str:
    def _attrs(key: str) -> str:
        if active == key or (active == "episode" and key == "home"):
            return 'class="nav-link is-active" aria-current="page"' if active == key else 'class="nav-link is-active"'
        return 'class="nav-link"'

    return f"""
    <header class="site-header">
      <div class="container header-inner">
        <a class="brand" href="{root_to_en}index.html" aria-label="SlopWowToon Home">
          {_EN_BRAND_SVG}
          <span class="brand-text">
            <span class="brand-name">{EN_SITE_NAME}</span>
            <span class="brand-tag">ORIGINAL COMICS</span>
          </span>
        </a>
        <nav class="site-nav" aria-label="Primary navigation">
          <a {_attrs('home')} href="{root_to_en}index.html">Strips</a>
          <a {_attrs('cast')} href="{root_to_en}cast.html">Cast</a>
          <button type="button" class="nav-pill-random js-random-ep" title="Jump to a random comic strip">🎲 Random Strip</button>
          <a class="nav-x-cta" href="{X_PROFILE_URL}" target="_blank" rel="noopener noreferrer">Follow {X_HANDLE} ↗</a>
        </nav>
      </div>
    </header>
    """.strip()


def _en_footer(total_episodes: int, root_to_en: str = "") -> str:
    return f"""
    <footer class="site-footer">
      <div class="container footer-inner">
        <div class="footer-brand">
          <div class="footer-eyebrow"><span class="dot-sky" aria-hidden="true"></span>{EN_SITE_TAGLINE}</div>
          <p class="footer-desc">
            Original 2.5-head chibi fantasy MMO comedy strips starring 9 quirky heroes and 2 loyal companions.
            Currently featuring <strong>{total_episodes} original strips</strong> in the archive.
          </p>
        </div>
        <div class="footer-links">
          <a href="{root_to_en}index.html">All Strips</a>
          <a href="{root_to_en}cast.html">Meet the Cast</a>
          <a href="{X_PROFILE_URL}" target="_blank" rel="noopener noreferrer">X ({X_HANDLE}) ↗</a>
        </div>
      </div>
      <div class="container footer-legal">
        <p class="legal-notice">{EN_LEGAL_NOTICE}</p>
      </div>
    </footer>
    <button type="button" id="backToTopBtn" class="back-to-top" aria-label="Back to top" hidden>↑ Top</button>
    <div id="toast" class="toast" role="status" aria-live="polite" hidden></div>
    """.strip()


def _en_cast_chip(name: str, root_to_en: str = "") -> str:
    member, prof = resolve_en_cast_profile(name)
    color = member.color_hex if member else "#111318"
    label = html.escape(prof.name if prof else name)
    target = f"{root_to_en}cast.html#{html.escape(prof.id)}" if prof else f"{root_to_en}cast.html"
    return (
        f'<a class="cast-chip" href="{target}">'
        f'<span class="cast-dot" style="background:{html.escape(color)};"></span>'
        f"{label}</a>"
    )


def _en_episode_card(ep: dict[str, Any], *, root_to_en: str = "", include_filter_attrs: bool = False) -> str:
    chips = "".join(
        f'<span class="mini-chip"><span class="cast-dot" style="background:{html.escape(ch["color"])};"></span>{html.escape(ch["name"])}</span>'
        for ch in ep["cast_chips"]
    )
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
    return f"""
            <article class="ep-card"{filter_attrs}>
              <a class="ep-card-link" href="{href}">
                <div class="ep-thumb-wrap">
                  <img src="{root_to_en}{html.escape(ep['thumb_image'])}" alt="EP.{ep['episode_number']} {html.escape(ep['title'])}" class="ep-thumb" width="800" height="600" loading="lazy" decoding="async">
                  <span class="thumb-cuts">{ep['cut_count']} panels</span>
                </div>
                <div class="ep-card-body">
                  <div class="meta-row">
                    <span class="ep-index">EP.{ep['episode_number']}</span>
                    <span class="meta-date">{html.escape(ep['date_short'])}</span>
                    <span class="ep-read-mark" hidden>✓ Read</span>
                  </div>
                  <h3 class="ep-card-title">{html.escape(ep['title'])}</h3>
                  <p class="ep-card-sub">{html.escape(ep['subtitle'])}</p>
                  <div class="mini-chip-row">{chips}</div>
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
    banner_rel_in_en: str,
    avatar_rel_in_en: str,
    og_rel_from_site: str,
    main_css_qs: str,
    en_css_qs: str,
    en_js_qs: str,
) -> str:
    newest_first = list(reversed(en_episodes))
    latest = newest_first[0] if newest_first else None
    page_title = f"{EN_SITE_NAME} — {EN_SITE_TAGLINE}"
    social_meta = _en_social_meta(
        title=page_title,
        description=EN_SITE_DESCRIPTION,
        og_type="website",
        en_path_from_site_root="en/",
        image_rel_from_site_root=og_rel_from_site,
        base_url=base_url,
        root_to_site="../",
    )

    banner_html = ""
    if banner_rel_in_en:
        banner_html = f"""
        <section class="en-banner-showcase" aria-label="SlopWowToon Banner">
          <img src="{html.escape(banner_rel_in_en)}" alt="SlopWowToon Original Azeroth Chibi Comedy Strips Banner" width="1500" height="500" loading="eager" decoding="async">
        </section>
        """

    hero_html = ""
    if latest:
        latest_href = f"episodes/{html.escape(latest['episode_id'])}.html"
        latest_chips = "".join(_en_cast_chip(c, "") for c in latest["cast_used"])
        hero_html = f"""
        <section class="hero-section" aria-label="Latest comic strip" data-enter="2">
          <div class="hero-card">
            <a class="hero-thumb-link" href="{latest_href}" aria-label="Read latest strip EP.{latest['episode_number']} {html.escape(latest['title'])}">
              <img src="{html.escape(latest['thumb_image'])}" alt="EP.{latest['episode_number']} {html.escape(latest['title'])}" class="hero-thumb" width="800" height="600" loading="eager" decoding="async" fetchpriority="high">
              <span class="thumb-cuts">{latest['cut_count']} panels</span>
            </a>
            <div class="hero-body">
              <div class="meta-row hero-meta-top">
                <span class="hero-kicker">LATEST</span>
                <span class="ep-index">EP.{latest['episode_number']}</span>
                <span class="meta-sep" aria-hidden="true">·</span>
                <span class="meta-date">{html.escape(latest['date_short'])}</span>
              </div>
              <h2 class="hero-title"><a href="{latest_href}">{html.escape(latest['title'])}</a></h2>
              <p class="hero-sub">{html.escape(latest['subtitle'])}</p>
              <div class="chip-row">{latest_chips}</div>
              <div class="hero-actions">
                <a class="btn btn-primary" href="{latest_href}">Read Latest Strip →</a>
                <a class="btn btn-outline" href="cast.html">Meet the Cast</a>
              </div>
            </div>
          </div>
        </section>
        """

    x_avatar_img = (
        f'<img src="{html.escape(avatar_rel_in_en)}" alt="SlopWowToon Avatar" class="x-promo-avatar" width="64" height="64" loading="lazy">'
        if avatar_rel_in_en
        else ""
    )
    x_promo_html = f"""
    <section class="x-promo-banner" aria-label="Follow SlopWowToon on X">
      <div class="x-promo-left">
        {x_avatar_img}
        <div>
          <div class="x-promo-kicker">OFFICIAL X CHANNEL · {X_HANDLE}</div>
          <h2 class="x-promo-title">Fresh Azeroth chibi comedy strips straight to your feed</h2>
          <p class="x-promo-sub">Dungeon wipes, buff macros, sketchy rogues, and zero-chill tanks — bite-sized 6-panel original comics.</p>
        </div>
      </div>
      <div class="x-promo-actions">
        <a class="btn-x-follow" href="{X_PROFILE_URL}" target="_blank" rel="noopener noreferrer">Follow {X_HANDLE} on X ↗</a>
      </div>
    </section>
    """

    cast_chips = [
        f'<button type="button" class="filter-chip is-active" data-cast="" aria-pressed="true">All <span class="filter-count">{len(en_episodes)}</span></button>'
    ]
    for c in cast_payload:
        avatar_markup = (
            f'<img class="filter-avatar" src="../{html.escape(c["portrait"])}" alt="" width="24" height="24" loading="lazy" decoding="async">'
            if c.get("portrait")
            else f'<span class="cast-dot" style="background:{html.escape(c["color_hex"])};"></span>'
        )
        cast_chips.append(
            f'<button type="button" class="filter-chip" data-cast="{html.escape(c["name"])}" aria-pressed="false">'
            f"{avatar_markup}"
            f'<span class="filter-name">{html.escape(c["name"])}</span>'
            f'<span class="filter-count">{c["episode_count"]}</span></button>'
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
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(page_title)}</title>
{social_meta}
{_en_head_assets("../", "", main_css_qs, en_css_qs)}
</head>
<body data-page="home">
  <a class="skip-link" href="#main-content">Skip to content</a>
  {_en_nav("home", "")}

  <main id="main-content" class="container main-content">
    <section class="masthead" data-enter="1">
      <div class="masthead-main">
        <p class="masthead-eyebrow"><span class="dot-sky" aria-hidden="true"></span>ORIGINAL CHIBI FANTASY MMO WEBCOMIC</p>
        <h1 class="masthead-title">{EN_SITE_NAME}</h1>
        <p class="masthead-sub">Bite-sized 6-panel Azeroth comedy strips starring 9 original chibi adventurers and 2 tiny companions. Pure white panels, instant punchlines.</p>
      </div>
      <div class="masthead-stats" aria-label="Archive summary">
        <span class="stat-item"><strong>{len(en_episodes)}</strong> Original Strips</span>
        <span class="stat-item"><strong>9</strong> Chibi Heroes · 2 Pets</span>
        <span class="stat-item"><strong>{X_HANDLE}</strong> on X</span>
      </div>
    </section>

    {banner_html}
    {hero_html}
    {x_promo_html}

    <section class="archive-section" aria-label="All strips">
      <div class="section-head">
        <div>
          <h2 class="section-title">All Original Strips</h2>
          <p class="section-meta" id="resultCountMeta">Showing {len(en_episodes)} of {len(en_episodes)} original strips</p>
        </div>
        <div class="controls-right">
          <div class="search-box">
            <svg class="search-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <circle cx="11" cy="11" r="8"></circle>
              <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
            </svg>
            <input type="search" id="searchInput" class="search-input" placeholder="Search title, joke, or class..." aria-label="Search comic strips" autocomplete="off">
          </div>
          <select id="sortSelect" class="ep-jump-select" aria-label="Sort strips">
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
          </select>
        </div>
      </div>

      <div class="cast-filter-bar" id="castFilterBar" role="group" aria-label="Filter by character">
        {''.join(cast_chips)}
      </div>

      <div class="episode-grid" id="episodeGrid">
        {cards_html}
      </div>

      <div id="emptyState" class="empty-filter" hidden>
        <p class="empty-filter-title">No matching strips found.</p>
        <p class="empty-filter-sub">Try clearing the search query or character filter.</p>
        <button type="button" id="resetFiltersBtn" class="btn btn-outline">Reset filters</button>
      </div>
    </section>
  </main>

  {_en_footer(len(en_episodes), "")}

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
    main_css_qs: str,
    en_css_qs: str,
    en_js_qs: str,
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

    page_title = f"EP.{current_ep['episode_number']} {current_ep['title']} — {EN_SITE_NAME}"
    og_img_from_site = f"en/{current_ep['thumb_image'].split('?', 1)[0]}"
    en_path_from_site = f"en/episodes/{current_ep['episode_id']}.html"
    clean_base = (base_url or "").strip().rstrip("/")
    share_url = f"{clean_base}/{en_path_from_site}" if clean_base else en_path_from_site

    tweet_text = f"EP.{current_ep['episode_number']}: {current_ep['title']} — {current_ep['subtitle']} via {X_HANDLE} #WorldOfWarcraft #WoWClassic #Webcomic"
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
    )

    chips_html = "".join(_en_cast_chip(c, root_to_en) for c in current_ep["cast_used"])
    total_pages = len(current_ep["page_images"])
    pages_html = "".join(
        f'<figure class="reader-page-item"><figcaption class="reader-page-label">PAGE {p_idx:02d} / {total_pages:02d}</figcaption>'
        f'<img src="{root_to_en}{html.escape(p_rel)}" alt="EP.{current_ep["episode_number"]} Page {p_idx}" class="reader-page-img" loading="lazy" decoding="async"></figure>'
        for p_idx, p_rel in enumerate(current_ep["page_images"], start=1)
    )

    jump_options = "".join(
        f'<option value="{html.escape(e["episode_id"])}"'
        f'{" selected" if e["episode_id"] == current_ep["episode_id"] else ""}>'
        f'EP.{e["episode_number"]} · {html.escape(e["title"])}</option>'
        for e in reversed(en_episodes)
    )

    def _pager_card(target: dict[str, Any] | None, is_next: bool) -> str:
        if not target:
            if is_next:
                return '<div class="nav-ep-card nav-ep-next is-disabled"><div class="nav-ep-info"><span class="nav-ep-dir">Next Strip →</span><strong class="nav-ep-title">You\'re caught up on the latest strip!</strong><span class="nav-ep-sub">Try Random Strip or follow @slopwowtoon on X.</span></div></div>'
            return '<div class="nav-ep-card is-disabled"><div class="nav-ep-info"><span class="nav-ep-dir">← Previous Strip</span><strong class="nav-ep-title">This is Episode 1</strong><span class="nav-ep-sub">Binge forward from the beginning.</span></div></div>'
        href = f"{root_to_en}episodes/{html.escape(target['episode_id'])}.html"
        thumb = (
            f'<div class="nav-ep-thumb-wrap">'
            f'<img src="{root_to_en}{html.escape(target["thumb_image"])}" alt="EP.{target["episode_number"]} {html.escape(target["title"])}" class="nav-ep-thumb" width="800" height="600" loading="lazy" decoding="async">'
            f"</div>"
        )
        if is_next:
            return (
                f'<a class="nav-ep-card nav-ep-next" href="{href}">'
                f'<div class="nav-ep-info">'
                f'<span class="nav-ep-dir nav-ep-dir-accent">Next Strip <kbd class="key-hint" aria-hidden="true">→</kbd></span>'
                f'<strong class="nav-ep-title">EP.{target["episode_number"]} {html.escape(target["title"])}</strong>'
                f'<span class="nav-ep-sub">{html.escape(target["subtitle"])}</span>'
                f"</div>{thumb}</a>"
            )
        return (
            f'<a class="nav-ep-card" href="{href}">'
            f"{thumb}"
            f'<div class="nav-ep-info">'
            f'<span class="nav-ep-dir"><kbd class="key-hint" aria-hidden="true">←</kbd> Previous Strip</span>'
            f'<strong class="nav-ep-title">EP.{target["episode_number"]} {html.escape(target["title"])}</strong>'
            f'<span class="nav-ep-sub">{html.escape(target["subtitle"])}</span>'
            f"</div></a>"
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
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(page_title)}</title>
{social_meta}
{_en_head_assets(root_to_site, root_to_en, main_css_qs, en_css_qs)}
</head>
<body data-page="episode">
  <a class="skip-link" href="#main-content">Skip to strip</a>
  <div class="read-progress" aria-hidden="true"><div class="read-progress-bar" id="readProgressBar"></div></div>
  {_en_nav("episode", root_to_en)}

  <main id="main-content" class="container reader-container">
    <div id="episodeRoot">
      <div class="reader-top-bar">
        <a class="back-link" href="{root_to_en}index.html">← All Strips</a>
        <div class="reader-mode-toggle" role="group" aria-label="Reading view mode">
          <button type="button" class="mode-btn is-active" data-mode="full" aria-pressed="true">Full Strip</button>
          <button type="button" class="mode-btn" data-mode="pages" aria-pressed="false">By Page</button>
        </div>
        <div class="reader-top-actions">
          <select id="epJumpSelect" class="ep-jump-select" aria-label="Jump to strip">{jump_options}</select>
          <button type="button" class="btn btn-outline btn-sm js-share-url" data-share-url="{html.escape(share_url)}">🔗 Copy Link</button>
        </div>
      </div>

      <header class="episode-header" data-enter="1">
        <div class="meta-row">
          <span class="ep-index" id="epBadge">EP.{current_ep['episode_number']}</span>
          <span class="meta-sep" aria-hidden="true">·</span>
          <span class="meta-date" id="epDate">{html.escape(current_ep['date_short'])}</span>
          <span class="meta-sep" aria-hidden="true">·</span>
          <span class="meta-cuts" id="epCuts">{current_ep['cut_count']}-panel original strip</span>
        </div>
        <h1 class="episode-title" id="epTitle">{html.escape(current_ep['title'])}</h1>
        <p class="episode-sub" id="epSub">{html.escape(current_ep['subtitle'])}</p>
        <div class="episode-header-foot">
          <div class="chip-row" id="epCastRow">{chips_html}</div>
          <a class="btn-x-share" href="{html.escape(x_intent_url)}" target="_blank" rel="noopener noreferrer">Share on X ↗</a>
        </div>
      </header>

      <section class="comic-stage" aria-label="Comic panels">
        <div id="readerFullView" class="reader-full-view">
          <img src="{root_to_en}{html.escape(current_ep['full_image'])}" alt="EP.{current_ep['episode_number']} {html.escape(current_ep['title'])} full comic strip" class="reader-full-img" width="900" loading="eager" decoding="async" fetchpriority="high">
        </div>
        <div id="readerPagesView" class="reader-pages-view" hidden>
          {pages_html}
        </div>
      </section>

      <section class="episode-action-strip" aria-label="Share and follow">
        <div class="action-strip-copy">
          <strong>Enjoyed this Azeroth comic strip?</strong>
          <span>Share it with your guildies on X or follow {X_HANDLE} for new episodes!</span>
        </div>
        <div class="action-strip-btns">
          <a class="btn-x-share" href="{html.escape(x_intent_url)}" target="_blank" rel="noopener noreferrer">Share on X ↗</a>
          <button type="button" id="shareCopyBtn" class="btn btn-outline btn-sm js-share-url" data-share-url="{html.escape(share_url)}">🔗 Copy Link</button>
          <button type="button" id="bottomRandomBtn" class="btn btn-primary btn-sm js-random-ep">🎲 Random Strip</button>
        </div>
      </section>

      <nav class="episode-pager" id="epPager" aria-label="Episode navigation">
        {_pager_card(prev_ep, False)}
        {_pager_card(next_ep, True)}
      </nav>

      <section class="recommend-section" id="epRecommendSection" aria-label="More original strips">
        <div class="section-head">
          <div>
            <h2 class="section-title">More Original Strips</h2>
            <p class="section-meta">Keep scrolling through Azeroth chaos.</p>
          </div>
          <a class="btn btn-outline btn-sm" href="{root_to_en}index.html">All Strips →</a>
        </div>
        <div class="recommend-grid" id="epRecommendGrid">
          {rec_cards_html}
        </div>
      </section>
    </div>
  </main>

  {_en_footer(len(en_episodes), root_to_en)}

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
    main_css_qs: str,
    en_css_qs: str,
    en_js_qs: str,
) -> str:
    page_title = f"Meet the Chibi Cast — {EN_SITE_NAME}"
    social_meta = _en_social_meta(
        title=page_title,
        description="Meet all 9 original 2.5-head chibi adventurers and 2 adorable companions of SlopWowToon.",
        og_type="website",
        en_path_from_site_root="en/cast.html",
        image_rel_from_site_root=og_rel_from_site,
        base_url=base_url,
        root_to_site="../",
    )

    horde_cnt = sum(1 for c in cast_payload if c["faction"] == "Horde")
    ally_cnt = sum(1 for c in cast_payload if c["faction"] == "Alliance")
    sky_cnt = sum(1 for c in cast_payload if c["faction"] == "Neutral-Skyborne")

    cards: list[str] = []
    for idx, c in enumerate(cast_payload, start=1):
        appearances = [ep for ep in en_episodes if c["name"] in ep["cast_used"]]
        app_links = "".join(
            f'<a class="cast-ep-link" href="episodes/{html.escape(ep["episode_id"])}.html">EP.{ep["episode_number"]} {html.escape(ep["title"])}</a>'
            for ep in reversed(appearances[:5])
        ) or '<span class="cast-ep-empty">Coming in upcoming strips!</span>'

        tags_html = "".join(f'<span class="alias-tag">#{html.escape(t)}</span>' for t in c["tags"])
        avatar_html = (
            f'<img src="../{html.escape(c["portrait"])}" alt="{html.escape(c["name"])} chibi portrait" class="cast-avatar" width="360" height="360" loading="lazy">'
            if c.get("portrait")
            else ""
        )
        turnaround_html = ""
        if c.get("turnaround"):
            t_src = f"../{html.escape(c['turnaround'])}"
            turnaround_html = (
                f'<div class="cast-turnaround-wrap">'
                f'<button type="button" class="cast-turnaround-btn" data-lightbox-src="{t_src}" '
                f'aria-label="Enlarge {html.escape(c["name"])} 3-view character turnaround">'
                f'<span class="cast-turnaround-stage"><img src="{t_src}" alt="{html.escape(c["name"])} 3-view turnaround sheet" class="cast-turnaround-img" loading="lazy"></span>'
                f'<span class="cast-turnaround-caption">2.5-Head SD 3-View Sheet · Zoom ↗</span>'
                f"</button></div>"
            )
        comp_html = ""
        if c.get("companion_name") and c.get("companion_turnaround"):
            ct_src = f"../{html.escape(c['companion_turnaround'])}"
            cn = html.escape(c["companion_name"])
            comp_html = (
                f'<div class="cast-turnaround-wrap">'
                f'<button type="button" class="cast-turnaround-btn" data-lightbox-src="{ct_src}" '
                f'aria-label="Enlarge companion {cn} turnaround">'
                f'<span class="cast-turnaround-stage"><img src="{ct_src}" alt="{cn} companion turnaround sheet" class="cast-turnaround-img" loading="lazy"></span>'
                f'<span class="cast-turnaround-caption">Companion Pet · {cn} · Zoom ↗</span>'
                f"</button></div>"
            )

        cards.append(
            f"""
            <article class="cast-card" id="{html.escape(c['id'])}" data-faction="{html.escape(c['faction'])}">
              <div class="cast-card-accent" style="background:{html.escape(c['color_hex'])};"></div>
              <div class="cast-card-top">
                <div class="cast-avatar-wrap">{avatar_html}</div>
                <div class="cast-identity">
                  <div class="cast-index-row">
                    <span class="cast-num">0{idx}</span>
                    <span class="cast-race-label">
                      <span class="cast-dot" style="background:{html.escape(c['color_hex'])};"></span>
                      {html.escape(c['race'])} · {html.escape(c['wow_class'])} · {html.escape(c['faction_label'])}
                    </span>
                  </div>
                  <h3 class="cast-name">{html.escape(c['name'])}</h3>
                  <p class="cast-role">{html.escape(c['role_tag'])}</p>
                </div>
              </div>
              <p class="cast-bio">{html.escape(c['personality'])}</p>
              {turnaround_html}
              {comp_html}
              <div class="alias-row">{tags_html}</div>
              <div class="cast-card-foot">
                <div class="cast-foot-label">Featured Strips ({len(appearances)})</div>
                <div class="cast-ep-list">{app_links}</div>
                <a class="cast-filter-link" href="index.html?cast={quote(c['name'], safe='')}">Filter strips with {html.escape(c['name'])} →</a>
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
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(page_title)}</title>
{social_meta}
{_en_head_assets("../", "", main_css_qs, en_css_qs)}
</head>
<body data-page="cast">
  <a class="skip-link" href="#main-content">Skip to cast</a>
  {_en_nav("cast", "")}

  <main id="main-content" class="container main-content">
    <section class="masthead">
      <div class="masthead-main">
        <p class="masthead-eyebrow"><span class="dot-sky" aria-hidden="true"></span>ORIGINAL CHIBI SQUAD · 9 HEROES + 2 COMPANIONS</p>
        <h1 class="masthead-title">Meet the Cast</h1>
        <p class="masthead-sub">Nine 2.5-head chibi adventurers and two round sidekicks powering every dungeon wipe, buff ambush, and chaotic raid speech in SlopWowToon.</p>
      </div>
      <div class="masthead-stats" aria-label="Cast summary">
        <span class="stat-item"><strong>9</strong> Main Heroes</span>
        <span class="stat-item"><strong>2</strong> Companion Pets</span>
        <span class="stat-item">3-View Turnarounds</span>
      </div>
    </section>

    <section class="cast-grid-section" aria-label="Character profiles">
      <div class="section-head">
        <div>
          <h2 class="section-title">Character Profiles (9)</h2>
          <p class="section-meta" id="castCountMeta">Filter by faction or click any 3-view sheet to zoom in.</p>
        </div>
        <div class="faction-filter-bar" id="castFactionFilter" role="group" aria-label="Filter by faction">
          <button type="button" class="filter-chip is-active" data-faction="" aria-pressed="true">All 9</button>
          <button type="button" class="filter-chip" data-faction="Horde" aria-pressed="false">Horde <span class="filter-count">{horde_cnt}</span></button>
          <button type="button" class="filter-chip" data-faction="Alliance" aria-pressed="false">Alliance <span class="filter-count">{ally_cnt}</span></button>
          <button type="button" class="filter-chip" data-faction="Neutral-Skyborne" aria-pressed="false">Skyborne <span class="filter-count">{sky_cnt}</span></button>
        </div>
      </div>
      <div class="cast-grid" id="castGrid">
        {''.join(cards)}
      </div>
    </section>
  </main>

  <div id="lightbox" class="lightbox" hidden aria-modal="true" role="dialog" aria-label="Image zoom">
    <button type="button" id="lightboxClose" class="lightbox-close" aria-label="Close">✕</button>
    <figure class="lightbox-figure">
      <img id="lightboxImg" alt="Turnaround preview" class="lightbox-img">
      <figcaption id="lightboxCaption" class="lightbox-caption"></figcaption>
    </figure>
  </div>

  {_en_footer(len(en_episodes), "")}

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
) -> list[str]:
    """Build the standalone English web archive under `site_dir / 'en'`.

    Returns a list of generated canonical URLs (for inclusion in root `sitemap.xml`).
    """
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
    en_ep_html_dir = en_root / "episodes"
    en_data_dir = en_root / "data"

    for d in (en_root, en_assets_dir, en_ep_assets_dir, en_branding_dir, en_ep_html_dir, en_data_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Sync public-safe branding assets (header banner, avatar, OG card)
    x_branding_src = assets_dir / "x_branding"
    banner_rel_in_en = ""
    avatar_rel_in_en = ""
    og_rel_from_site = "assets/cast/cast_sheet_c.jpg"

    if x_branding_src.exists():
        b_src = x_branding_src / "header_banner_1500x500.png"
        if b_src.exists():
            b_dst = en_branding_dir / "header_banner_1500x500.png"
            _copy_if_diff(b_src, b_dst)
            banner_rel_in_en = f"assets/branding/header_banner_1500x500.png{_hash_qs(b_dst)}"
        a_src = x_branding_src / "profile_avatar_800x800.png"
        if a_src.exists():
            a_dst = en_branding_dir / "profile_avatar_800x800.png"
            _copy_if_diff(a_src, a_dst)
            avatar_rel_in_en = f"assets/branding/profile_avatar_800x800.png{_hash_qs(a_dst)}"
        og_src = x_branding_src / "og_card_1200x630.png"
        if og_src.exists():
            og_dst = en_branding_dir / "og_card_1200x630.png"
            _copy_if_diff(og_src, og_dst)
            og_rel_from_site = "en/assets/branding/og_card_1200x630.png"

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
                    "color": member.color_hex if member else "#111318",
                })

        en_site_episodes.append({
            "episode_id": rec.episode_id,
            "episode_number": rec.episode_number,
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

    if og_rel_from_site == "assets/cast/cast_sheet_c.jpg" and en_site_episodes:
        og_rel_from_site = f"en/{en_site_episodes[-1]['thumb_image'].split('?', 1)[0]}"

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

    en_css_path = en_assets_dir / "en_extra.css"
    en_js_path = en_assets_dir / "en_app.js"
    en_css_path.write_text(_EN_EXTRA_CSS, encoding="utf-8")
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
            banner_rel_in_en=banner_rel_in_en,
            avatar_rel_in_en=avatar_rel_in_en,
            og_rel_from_site=og_rel_from_site,
            main_css_qs=main_css_qs,
            en_css_qs=en_css_qs,
            en_js_qs=en_js_qs,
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
            main_css_qs=main_css_qs,
            en_css_qs=en_css_qs,
            en_js_qs=en_js_qs,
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
                main_css_qs=main_css_qs,
                en_css_qs=en_css_qs,
                en_js_qs=en_js_qs,
            ),
            encoding="utf-8",
        )

    (en_root / "cast.html").write_text(
        _render_en_cast(
            cast_payload,
            en_site_episodes,
            base_url=clean_base,
            og_rel_from_site=og_rel_from_site,
            main_css_qs=main_css_qs,
            en_css_qs=en_css_qs,
            en_js_qs=en_js_qs,
        ),
        encoding="utf-8",
    )

    sitemap_urls = [
        f"{canonical_base}/en/",
        f"{canonical_base}/en/cast.html",
        *(f"{canonical_base}/en/episodes/{e['episode_id']}.html" for e in en_site_episodes),
    ]
    return sitemap_urls
