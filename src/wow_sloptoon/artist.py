"""Single-cut SD comic illustrator powered by Google GenAI Interactions API (`gemini-nano-banana-2.1`).

Route A Single Canonical Art Style (2-to-2.5 head cute plump Korean anime SD chibi):
- Reference Image 1 is ALWAYS `assets/diorama_style_ref.jpg` (STYLE ONLY: 2-2.5 head round
  soft SD chibi proportions, thin crisp ink, clean 2-tier cel shading, lively gag faces,
  pure #FFFFFF background — never copy the characters from Ref 1).
- Active character 2.5-head turnaround sheets (`assets/turnarounds/<id>.jpg`) follow as
  COSTUME/HAIR/COLOR references only with lively dynamic scene poses (never static front A-pose).
- Fixed round companion mascot sheets (`hunter_bear.jpg`, `warlock_voidwalker.jpg`) attach
  automatically when Dwarf Hunter or Human Warlock appears.
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import mimetypes
from pathlib import Path
from typing import Any

from google import genai

from wow_sloptoon.cast import (
    build_character_anchors_block,
    get_companion_turnaround_paths,
    get_turnaround_paths,
    resolve_cast_member,
)
from wow_sloptoon.config import (
    DEFAULT_IMAGE_MODEL,
    SUPPORTED_IMAGE_MODELS,
    Settings,
    load_settings,
    require_paid_api_opt_in,
)
from wow_sloptoon.models import ComicCut, EpisodeScript
from wow_sloptoon.wow_lore import (
    VISUAL_ANTI_HALLUCINATION_RULES,
    build_cut_visual_lore_hints,
    matches_lore_keyword,
)


_LEAN_CAST_GUARDRAILS: dict[str, str] = {
    "undead_paladin": "silver bob hair (never black/dark hair), round white skull cap, white-gold cape",
    "dwarf_hunter": "smooth beardless girl chin (zero beard)",
    "gnome_rogue": "bare twin pigtails (no hairpins)",
    "human_warlock": "no imp",
    "nightelf_priest": "no halo/wings",
}


_LEAN_CAST_NAMES: dict[str, str] = {
    "nightelf_priest": "Night Elf Priest",
}


def _build_lean_cast_line(characters: list[str]) -> str:
    """Short Ref-2-first cast summary: lets visual Ref 2 carry outfits while preserving key invariants."""
    parts: list[str] = []
    seen: set[str] = set()
    for raw in characters:
        member = resolve_cast_member(raw)
        if member is None:
            if raw.strip() and raw.strip() not in seen:
                seen.add(raw.strip())
                parts.append(raw.strip())
            continue
        if member.id in seen:
            continue
        seen.add(member.id)
        label = _LEAN_CAST_NAMES.get(member.id, member.id.replace("_", " ").title())
        notes: list[str] = []
        if member.id in _LEAN_CAST_GUARDRAILS:
            notes.append(_LEAN_CAST_GUARDRAILS[member.id])
        if member.companion_id == "hunter_bear":
            notes.append("+ Baby Bear (green scarf)")
        elif member.companion_id == "warlock_voidwalker":
            notes.append("+ floating purple Voidwalker (legless/mouthless)")
        parts.append(f"{label} ({'; '.join(notes)})" if notes else label)
    return "CAST: " + ", ".join(parts) if parts else ""


def _build_targeted_prop_hint(visual_prompt: str, characters: list[str]) -> str:
    """Emit concise WoW prop clarity notes ONLY when tricky props appear in this cut."""
    combined = f"{visual_prompt or ''} {' '.join(characters)}".lower()
    notes: list[str] = []
    for rule in VISUAL_ANTI_HALLUCINATION_RULES:
        if rule.key == "wow_forever_tooltips":
            continue
        if any(matches_lore_keyword(combined, k) for k in rule.korean_triggers) or any(
            matches_lore_keyword(combined, k) for k in rule.english_triggers
        ):
            notes.append(rule.artist_note)
            if len(notes) >= 3:
                break
    return ("PROPS: " + " ".join(notes)) if notes else ""


def _tooltip_clearance_note(cut: ComicCut) -> str:
    if not cut.item_tooltip:
        return ""
    corner = (cut.item_tooltip.preferred_corner or "auto").strip()
    if corner and corner != "auto":
        return f" Keep {corner.replace('_', '-')} corner open #FFFFFF for tooltip."
    return " Keep one open corner pure #FFFFFF for tooltip."


def _guess_mime_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed:
        return guessed
    if path.suffix.lower() == ".png":
        return "image/png"
    return "image/jpeg"


def _encode_image_base64(path: Path) -> tuple[str, str]:
    if not path.exists():
        raise FileNotFoundError(f"Reference image asset not found: {path}")
    raw = path.read_bytes()
    return base64.b64encode(raw).decode("ascii"), _guess_mime_type(path)


def build_cut_image_prompt(
    cut: ComicCut,
    *,
    attached_turnarounds: list[str] | None = None,
    attached_companions: list[str] | None = None,
    has_cast_sheet_fallback: bool = False,
    episode_anchor_label: str | None = None,
) -> str:
    """Construct a compact (1,200~1,900 char) positive-first 2-to-2.5 head cute SD comic cut prompt."""
    anchors = build_character_anchors_block(cut.characters)
    lore_hints = build_cut_visual_lore_hints(cut.visual_prompt, cut.characters)

    ref_lines = [
        "- Ref 1 (`style_master_ep077.jpg` / `diorama_style_ref.jpg`): STYLE ONLY — cute plump 2-to-2.5 head Korean anime SD chibi, "
        "thin crisp ink, clean 2-tier cel shading, simple cute anime dot nose, soft warm blush, lively gag faces, pure #FFFFFF. DO NOT copy Ref 1's characters!"
    ]
    next_idx = 2
    if attached_turnarounds:
        for label in attached_turnarounds:
            ref_lines.append(
                f"- Ref {next_idx} — {label}: COSTUME/HAIR/COLOR ONLY, natural dynamic scene pose."
            )
            next_idx += 1
    elif has_cast_sheet_fallback:
        ref_lines.append(
            f"- Ref {next_idx} — cast sheet: COSTUME/HAIR/COLOR ONLY in cute 2-to-2.5 head SD style, dynamic pose."
        )
        next_idx += 1
    if attached_companions:
        for comp_label in attached_companions:
            ref_lines.append(
                f"- Ref {next_idx} — {comp_label}: cute round SD mascot reacting beside owner."
            )
            next_idx += 1
    if episode_anchor_label:
        ref_lines.append(
            f"- Ref {next_idx} — {episode_anchor_label}: EPISODE CONTINUITY ANCHOR — keep identical line weight, palette, and proportions."
        )
    refs_block = "\n".join(ref_lines)

    tooltip_note = _tooltip_clearance_note(cut)
    if cut.wordless:
        framing_note = (
            "FRAME: Solo silent big bust-up/close-up filling 75-85% canvas height with exaggerated gag face "
            "on pure #FFFFFF (instant silent comedic impact; no bubble space needed)."
        )
    elif cut.layout_slot == "top":
        framing_note = (
            "FRAME (4:3 top): Match the beat's natural camera scale (wide gag, waist-up, OTS, or action full-body — "
            f"never stiff standing poses). Keep top 30% pure #FFFFFF open for bubble; speaker: {cut.tail_target}.{tooltip_note}"
        )
    else:
        framing_note = (
            "FRAME (16:9): Match the beat's natural camera scale (wide gag, waist-up, OTS, or action full-body — "
            f"never stiff standing poses) with clean pure #FFFFFF bubble space near {cut.tail_target}.{tooltip_note}"
        )

    return (
        "Draw 1 Korean anime gag comic cut in cute plump 2-to-2.5 head SD chibi style (Ref 1) that tells the joke visually at a glance.\n"
        f"REFS:\n{refs_block}\n"
        f"{anchors}\n"
        f"SCENE (#{cut.cut_index}): {cut.visual_prompt.strip()}\n"
        f"{framing_note}\n"
        f"{lore_hints}\n"
        "RULES: All extras, mobs, bosses, NPCs, mounts, animals, or bodies MUST match cute 2-to-2.5 head SD style. "
        "Clean #FFFFFF backdrop & bubble margins (compact props, ground touch, and playful localized comic effects like puffs, sweat drops, sparkles, or motion lines are welcome; no full-bleed dark backdrop box or panel borders). "
        "Zero text, letters, digits, speech bubbles, SFX, watermarks."
    )


def _resolve_dual_master_refs(
    ref2_combo_path: Path,
    *,
    episode_anchor_path: Path | None = None,
    settings: Settings | None = None,
) -> tuple[Path, Path, Path, str]:
    """Resolve the canonical 3-Ref Dual-Master paths and Ref 3 role note."""
    cfg = settings or load_settings()
    ref2_resolved = Path(ref2_combo_path).resolve()
    if not ref2_resolved.exists():
        raise FileNotFoundError(f"Ref 2 combo sheet not found: {ref2_resolved}")
    ref1 = (cfg.style_master_path if cfg.style_master_path.exists() else cfg.style_ref_path).resolve()
    if episode_anchor_path is not None and Path(episode_anchor_path).exists():
        ref3 = Path(episode_anchor_path).resolve()
        ref3_note = "EPISODE CONTINUITY ANCHOR — keep the same line weight, cel palette, and proportions as cut_01."
    else:
        ref3 = (cfg.style_companion_path if cfg.style_companion_path.exists() else cfg.style_ref_path).resolve()
        ref3_note = (
            "WHITE-MARGIN & SD PROPORTION ANCHOR ONLY — match clean #FFFFFF outer margins and 2.5-head charm "
            "(do not copy character, pose, or bubble)."
        )
    return ref1, ref2_resolved, ref3, ref3_note


def _build_lean_framing_line(cut: ComicCut) -> str:
    tip = _tooltip_clearance_note(cut)
    if cut.wordless:
        return "Silent big bust-up close-up (~78% height) on clean #FFFFFF backdrop (expressive comic shock/mood effects welcome)."
    if cut.layout_slot == "top":
        return (
            "Use the beat's natural shot scale (wide gag, waist-up, OTS, or action full-body — NEVER copy Ref 2's standing pose); "
            f"top ~30% open #FFFFFF for bubble ({cut.tail_target}).{tip}"
        )
    return (
        "Use the beat's natural shot scale (wide gag, waist-up, OTS, or action full-body — NEVER copy Ref 2's standing pose) "
        f"with #FFFFFF bubble room near {cut.tail_target}.{tip}"
    )


def build_flow_cut_prompt(
    cut: ComicCut,
    episode_id: str,
    ref2_combo_path: Path,
    *,
    episode_anchor_path: Path | None = None,
    settings: Settings | None = None,
) -> tuple[str, list[Path]]:
    """Build a paste-ready Dual-Master 3-Ref prompt for optional Google Flow (`--engine flow`).

    Intended only when explicitly opting into Google Flow (`flow.google.com`) after attaching
    the 3 returned reference images in order:
    - Reference 1: `assets/style_master_ep077.jpg` (style only)
    - Reference 2: per-cut cast/pet combo board (`data/raw_cuts/_new_refs/ref2/...`)
    - Reference 3: `assets/style_master_ep025.jpg` (Stage 1) OR approved `cut_01` anchor (Stage 2)
    """
    _ = episode_id
    ref1, ref2_resolved, ref3, ref3_note = _resolve_dual_master_refs(
        ref2_combo_path,
        episode_anchor_path=episode_anchor_path,
        settings=settings,
    )
    aspect_ratio = cut.aspect_ratio if cut.aspect_ratio in ("4:3", "16:9") else (
        "4:3" if cut.layout_slot == "top" else "16:9"
    )
    cast_line = _build_lean_cast_line(cut.characters)
    prop_hint = _build_targeted_prop_hint(cut.visual_prompt, cut.characters)
    framing = _build_lean_framing_line(cut)

    lines = [
        f"Draw 1 Korean anime gag comic panel in cute plump 2-to-2.5 head SD chibi style ({aspect_ratio}).",
        "Reference 1 (STYLE ONLY — 2-to-2.5 head cute plump Korean SD chibi, thin crisp ink, clean 2-tier cel shading, dot nose, lively expressive gag faces; do not copy Reference 1's character).",
        "Reference 2 (OUTFITS/PETS ONLY — match character looks and companion naturally, draw fresh dynamic acting).",
        f"Reference 3 ({ref3_note})",
        "",
    ]
    if cast_line:
        lines.append(cast_line)
    lines.append(f"SCENE (#{cut.cut_index}): {cut.visual_prompt.strip()}")
    lines.append(f"FRAMING: {framing}")
    if prop_hint:
        lines.append(prop_hint)
    lines.append(
        "STYLE & FX: Clean #FFFFFF outer margins and bubble space; compact props, ground touch, and playful "
        "localized comic effects (mischief puffs, sweat drops, sparkles, shock bursts, motion lines) are welcome. "
        "No full-bleed dark/grey backdrop box, panel borders, text, letters, digits, speech bubbles, or watermarks. "
        "Match all extras/NPCs/mobs to cute 2-to-2.5 head SD."
    )
    return "\n".join(lines), [ref1, ref2_resolved, ref3]


def build_builtin_cut_brief(
    cut: ComicCut,
    episode_id: str,
    ref2_combo_path: Path,
    *,
    episode_anchor_path: Path | None = None,
    settings: Settings | None = None,
    filename_prefix: str | None = None,
) -> tuple[str, list[Path]]:
    """Build a lean, visual-storytelling-first 3-Ref brief for the default zero-cost built-in `image-generator`.

    Two-Stage Dual-Master 3-Ref Lock (lets visual refs carry style & outfits so the prompt focuses on acting):
    - Ref 1: `assets/style_master_ep077.jpg` (fallback `diorama_style_ref.jpg`) — thin ink, 2-tier cel, lively SD faces
    - Ref 2: workspace-staged combo board (`data/raw_cuts/_new_refs/ref2/...`) — active cast + pets
    - Ref 3: `assets/style_master_ep025.jpg` (Stage 1 `cut_01`) OR approved `cut_01` anchor (Stage 2 `cut_02..N`)
    """
    ref1, ref2_resolved, ref3, ref3_note = _resolve_dual_master_refs(
        ref2_combo_path,
        episode_anchor_path=episode_anchor_path,
        settings=settings,
    )

    aspect_ratio = cut.aspect_ratio if cut.aspect_ratio in ("4:3", "16:9") else (
        "4:3" if cut.layout_slot == "top" else "16:9"
    )
    prefix = filename_prefix or f"{episode_id}_cut_{cut.cut_index:02d}_v2"
    cast_line = _build_lean_cast_line(cut.characters)
    prop_hint = _build_targeted_prop_hint(cut.visual_prompt, cut.characters)
    framing = _build_lean_framing_line(cut)

    lines = [
        f"Generate ONCE only. Prefix: {prefix}. Ratio: {aspect_ratio}.",
        "ImagePaths (3 refs):",
        f"1) {ref1} (STYLE ONLY — 2-to-2.5 head cute plump Korean SD chibi, thin ink, 2-tier cel, dot nose, expressive gag faces; don't copy character)",
        f"2) {ref2_resolved} (OUTFITS/PETS ONLY — match looks naturally, draw fresh dynamic acting)",
        f"3) {ref3} ({ref3_note})",
        "",
    ]
    if cast_line:
        lines.append(cast_line)
    lines.append(f"SCENE (#{cut.cut_index}): {cut.visual_prompt.strip()}")
    lines.append(f"FRAMING: {framing}")
    if prop_hint:
        lines.append(prop_hint)
    lines.append(
        "Clean #FFFFFF outer margins & bubble space (compact props, ground touch, and playful localized comic effects "
        "like puffs/sparkles/sweat drops/motion lines welcome; no full-bleed dark backdrop box, panel borders, text, "
        "letters, digits, or bubbles). Match all NPCs/mobs to 2-to-2.5 head SD. Reply ONLY with saved file path."
    )
    return "\n".join(lines), [ref1, ref2_resolved, ref3]


def _extract_image_bytes(interaction: Any) -> bytes:
    """Extract raw image bytes from a google-genai Interactions API image response."""
    output_image = getattr(interaction, "output_image", None)
    if output_image is not None:
        data = getattr(output_image, "data", None)
        if isinstance(data, bytes):
            return data
        if isinstance(data, str) and data.strip():
            return base64.b64decode(data)

    outputs = getattr(interaction, "outputs", None)
    if outputs:
        for item in reversed(outputs):
            item_type = getattr(item, "type", None) or (
                item.get("type") if isinstance(item, dict) else None
            )
            data = getattr(item, "data", None) or (
                item.get("data") if isinstance(item, dict) else None
            )
            if item_type == "image" and data:
                return data if isinstance(data, bytes) else base64.b64decode(data)

    raise ValueError("Gemini Interactions API response did not contain image output data.")


def _save_image_bytes(img_bytes: bytes, target_path: Path) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(img_bytes)
    return target_path


def resolve_image_model(model: str | None, settings: Settings) -> str:
    """Resolve and validate the selected Gemini image generation model."""
    selected = (model or settings.image_model or DEFAULT_IMAGE_MODEL).strip()
    if selected not in SUPPORTED_IMAGE_MODELS:
        allowed = ", ".join(SUPPORTED_IMAGE_MODELS)
        raise ValueError(
            f"Unsupported image model '{selected}'. Supported models: {allowed}"
        )
    return selected


def generate_cut_image(
    cut: ComicCut,
    output_path: Path,
    *,
    client: Any | None = None,
    settings: Settings | None = None,
    model: str | None = None,
    image_size: str = "1K",
    episode_anchor_path: Path | None = None,
) -> Path:
    """Generate a single pure-#FFFFFF 2-to-2.5 head cute SD comic cut via Gemini Interactions API."""
    cfg = settings or load_settings()
    target_model = resolve_image_model(model, cfg)

    if client is None:
        require_paid_api_opt_in("artist.generate_cut_image")
        if not cfg.gemini_api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Configure GEMINI_API_KEY in .env or environment."
            )
        client = genai.Client(api_key=cfg.gemini_api_key)

    style_b64, style_mime = _encode_image_base64(cfg.style_ref_path)
    turnaround_pairs = get_turnaround_paths(cut.characters, cfg.turnarounds_dir)
    companion_pairs = get_companion_turnaround_paths(cut.characters, cfg.turnarounds_dir)
    use_cast_fallback = len(turnaround_pairs) == 0
    has_ep_anchor = episode_anchor_path is not None and episode_anchor_path.exists()

    prompt = build_cut_image_prompt(
        cut,
        attached_turnarounds=[f"{m.name} ({m.id})" for m, _ in turnaround_pairs],
        attached_companions=[
            f"{m.companion_name} ({m.companion_id}, companion of {m.name})"
            for m, _ in companion_pairs
        ],
        has_cast_sheet_fallback=use_cast_fallback,
        episode_anchor_label=episode_anchor_path.name if has_ep_anchor else None,
    )

    # Attachment order: [prompt_text, Ref1=style_ref, Ref2..=active turnarounds (or cast_sheet fallback), Ref_pet=companions, Ref_anchor=cut_01]
    input_items: list[dict[str, Any]] = [
        {"type": "text", "text": prompt},
        {"type": "image", "data": style_b64, "mime_type": style_mime},
    ]
    if turnaround_pairs:
        for _member, turnaround_path in turnaround_pairs:
            t_b64, t_mime = _encode_image_base64(turnaround_path)
            input_items.append({"type": "image", "data": t_b64, "mime_type": t_mime})
    else:
        cast_b64, cast_mime = _encode_image_base64(cfg.cast_sheet_path)
        input_items.append({"type": "image", "data": cast_b64, "mime_type": cast_mime})
    for _owner, comp_path in companion_pairs:
        c_b64, c_mime = _encode_image_base64(comp_path)
        input_items.append({"type": "image", "data": c_b64, "mime_type": c_mime})
    if has_ep_anchor and episode_anchor_path is not None:
        a_b64, a_mime = _encode_image_base64(episode_anchor_path)
        input_items.append({"type": "image", "data": a_b64, "mime_type": a_mime})

    aspect_ratio = cut.aspect_ratio if cut.aspect_ratio in ("4:3", "16:9") else (
        "4:3" if cut.layout_slot == "top" else "16:9"
    )

    interaction = client.interactions.create(
        model=target_model,
        input=input_items,
        response_format={
            "type": "image",
            "aspect_ratio": aspect_ratio,
            "image_size": image_size,
        },
    )

    img_bytes = _extract_image_bytes(interaction)
    return _save_image_bytes(img_bytes, output_path)


def generate_episode_cuts(
    script: EpisodeScript,
    output_dir: Path,
    *,
    client: Any | None = None,
    settings: Settings | None = None,
    model: str | None = None,
    image_size: str = "1K",
    max_workers: int = 3,
) -> dict[int, Path]:
    """Generate raw cut images for all 4~7 cuts in an `EpisodeScript` (parallel when max_workers > 1)."""
    cfg = settings or load_settings()
    target_model = resolve_image_model(model, cfg)

    if client is None:
        require_paid_api_opt_in("artist.generate_episode_cuts")
        if not cfg.gemini_api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Configure GEMINI_API_KEY in .env or environment."
            )
        client = genai.Client(api_key=cfg.gemini_api_key)

    output_dir.mkdir(parents=True, exist_ok=True)
    worker_count = max(1, min(int(max_workers), len(script.cuts)))

    def _run_cut(cut: ComicCut) -> tuple[int, Path]:
        out_path = output_dir / f"cut_{cut.cut_index:02d}.png"
        saved = generate_cut_image(
            cut,
            out_path,
            client=client,
            settings=cfg,
            model=target_model,
            image_size=image_size,
        )
        return cut.cut_index, saved

    if worker_count == 1:
        cut_paths: dict[int, Path] = {}
        for cut in script.cuts:
            idx, saved = _run_cut(cut)
            cut_paths[idx] = saved
        return cut_paths

    results: dict[int, Path] = {}
    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        futures = [pool.submit(_run_cut, cut) for cut in script.cuts]
        for fut in futures:
            idx, saved = fut.result()
            results[idx] = saved
    return {k: results[k] for k in sorted(results.keys())}
