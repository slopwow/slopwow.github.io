"""Dynamic cast+companion reference board builder for Dual-Master 3-Ref Style Lock.

Solves the 3-image reference ceiling cleanly without over-stuffing prompts with text rules:
- Ref 1 (ALWAYS LOCKED): `assets/style_master_ep077.jpg` (fallback `assets/diorama_style_ref.jpg` —
  thin crisp ink, clean 2-tier cel shading, simple cute dot nose, plump 2-to-2.5 head SD feel)
- Ref 2 (DYNAMIC COMBO): 1 composite clean `#FFFFFF` front-view reference board combining active
  cast members + fixed companions (`hunter_bear`, `warlock_voidwalker`), saved inside the workspace
  staging folder (`data/raw_cuts/_new_refs/ref2/`) so image subagents always resolve the exact path
- Ref 3 (COMPANION / EPISODE ANCHOR): `assets/style_master_ep025.jpg` for Stage 1 `cut_01`
  (full-body white-margin charm & framing feel), then the approved `epXXX_cut_01` anchor for
  Stage 2 `cut_02..N` so every cut naturally stays in one consistent hand and palette
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from PIL import Image, ImageOps

from wow_sloptoon.cast import (
    get_companion_turnaround_paths,
    get_turnaround_paths,
)


def _crop_front_view(img: Image.Image) -> Image.Image:
    """Extract the clean front-view panel from a 3-view turnaround sheet (leftmost figure).

    Detects the vertical pure-white valley separating the front view from the side view
    so wide characters/companions (like Voidwalker bracers) are never clipped.
    """
    import numpy as np

    rgb = img.convert("RGB")
    w, h = rgb.size
    if w / max(h, 1) >= 1.45:
        arr = np.asarray(rgb)
        # Non-white pixel density per column (any channel < 240)
        col_ink = np.any(arr < 240, axis=(0, 2))
        # Find first inked segment (the leftmost front-view figure)
        ink_xs = np.flatnonzero(col_ink)
        if len(ink_xs) > 0:
            x_start = int(ink_xs[0])
            # Scan right from x_start until a wide pure-white gap (>= 18 px) past 22% width
            min_gap_x = max(x_start + 20, int(w * 0.22))
            max_scan_x = int(w * 0.48)
            run = 0
            split_x = int(w * 0.36)
            for x in range(min_gap_x, min(w, max_scan_x)):
                if not col_ink[x]:
                    run += 1
                    if run >= 18:
                        split_x = x - run // 2
                        break
                else:
                    run = 0
            front = rgb.crop((0, 0, split_x, h))
        else:
            front = rgb.crop((0, 0, int(w * 0.36), h))
    else:
        front = rgb

    # Tight-trim pure white outer border while keeping a small breathing margin
    inv = ImageOps.invert(front.convert("L"))
    mask = inv.point(lambda p: 255 if p > 12 else 0)
    bbox = mask.getbbox()
    if bbox:
        pad = 14
        x0 = max(0, bbox[0] - pad)
        y0 = max(0, bbox[1] - pad)
        x1 = min(front.size[0], bbox[2] + pad)
        y1 = min(front.size[1], bbox[3] + pad)
        front = front.crop((x0, y0, x1, y1))
    return front


def build_cut_cast_ref_sheet(
    character_names: Sequence[str],
    turnarounds_dir: Path,
    output_path: Path,
    *,
    include_companions: bool = True,
    target_height: int = 720,
    gap_px: int = 44,
    margin_px: int = 36,
) -> Path | None:
    """Compose a single pure-#FFFFFF horizontal cast+companion front-view reference board.

    Returns `output_path` if at least 1 character turnaround was resolved, else `None`.
    """
    turnaround_pairs = get_turnaround_paths(character_names, turnarounds_dir)
    companion_pairs = (
        get_companion_turnaround_paths(character_names, turnarounds_dir)
        if include_companions
        else []
    )
    if not turnaround_pairs and not companion_pairs:
        return None

    # Interleave each owner right next to their fixed companion so visual pairing is obvious.
    comp_by_owner = {owner.id: comp_path for owner, comp_path in companion_pairs}
    ordered_items: list[tuple[Path, float]] = []
    seen_comp: set[str] = set()
    for member, path in turnaround_pairs:
        ordered_items.append((path, 1.0))
        if member.id in comp_by_owner:
            ordered_items.append((comp_by_owner[member.id], 0.52))
            seen_comp.add(member.id)
    for owner, comp_path in companion_pairs:
        if owner.id not in seen_comp:
            ordered_items.append((comp_path, 0.52))
    if not ordered_items:
        return None

    panels: list[Image.Image] = []
    for img_path, rel_scale in ordered_items:
        with Image.open(img_path) as raw:
            cropped = _crop_front_view(raw)
        h_target = max(160, int(target_height * rel_scale))
        scale = h_target / max(cropped.size[1], 1)
        w_target = max(80, int(round(cropped.size[0] * scale)))
        resized = cropped.resize((w_target, h_target), Image.Resampling.LANCZOS)
        panels.append(resized)

    total_w = sum(p.size[0] for p in panels) + gap_px * (len(panels) - 1) + margin_px * 2
    max_h = max(p.size[1] for p in panels)
    total_h = max_h + margin_px * 2

    canvas = Image.new("RGB", (total_w, total_h), (255, 255, 255))
    cur_x = margin_px
    for panel in panels:
        # Bottom-align characters & companions on the same baseline
        y = margin_px + (max_h - panel.size[1])
        canvas.paste(panel, (cur_x, y))
        cur_x += panel.size[0] + gap_px

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, format="JPEG", quality=95, subsampling=0)
    return output_path
