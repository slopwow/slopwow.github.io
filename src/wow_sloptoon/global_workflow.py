"""Unified 6-language global `SlopWowToon` production workflow (`prep-cuts` & `publish-global`).

Models a single canonical `GlobalEpisodeBundle` JSON (shared visual skeleton + 6 native
transcreations) so brand-new chat sessions never need ad-hoc scratch scripts and cannot
desynchronize episode counts, numbers, or order across EN/DE/FR/ES/ZH/KO (`/en/`..`/ko/`).
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from wow_sloptoon.artist import build_builtin_cut_brief, build_flow_cut_prompt
from wow_sloptoon.config import load_settings
from wow_sloptoon.global_culture import audit_global_script
from wow_sloptoon.global_editions import (
    GLOBAL_LOCALE_ORDER,
    GLOBAL_LOCALES,
    build_all_locale_x_kits,
    compose_multilingual_episode,
    load_global_episodes,
)
from wow_sloptoon.global_scout import (
    expand_global_source_id_aliases,
    source_id_is_already_produced,
)
from wow_sloptoon.models import ComicCut, EpisodeScript, ItemTooltipSpec
from wow_sloptoon.ref_composer import build_cut_cast_ref_sheet
from wow_sloptoon.story_scoring import detect_archive_topic_overlap

LocaleCode = Literal["en", "de", "fr", "es", "zh", "ko"]
ArtEngine = Literal["flow", "builtin"]
_STORY_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")
_LEGACY_KR_SOURCE_RE = re.compile(
    r"^(?:kr_ep\d+(?:[._-].*)?|ep\d{2,4}(?:[._-].*)?|dc_wowforever:.*|\d{5,})$",
    re.IGNORECASE,
)


class GlobalCutSkeleton(BaseModel):
    """Shared visual/layout specification for one cut across all 6 languages."""

    model_config = ConfigDict(extra="forbid")

    cut_index: int = Field(..., ge=1, le=7)
    aspect_ratio: Literal["4:3", "16:9"] = "4:3"
    layout_slot: Literal["top", "bottom", "epilogue_box"] = "top"
    characters: list[str] = Field(..., min_length=1, max_length=2)
    speaker: str | None = None
    wordless: bool = False
    visual_prompt: str = Field(..., min_length=10)
    tail_target: Literal["left", "center", "right"] = "left"
    bubble_side: Literal["left", "center", "right"] | None = None

    @model_validator(mode="after")
    def _validate_wordless(self) -> "GlobalCutSkeleton":
        if self.wordless:
            self.speaker = None
            self.bubble_side = None
        return self


class LocaleTranslation(BaseModel):
    """Native transcreation payload for a single target language."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=2)
    subtitle: str = Field(..., min_length=2)
    x_hook: str = Field(..., min_length=4)
    dialogues: dict[str, str] = Field(default_factory=dict)
    tooltips: dict[str, ItemTooltipSpec] = Field(default_factory=dict)


class GlobalEpisodeBundle(BaseModel):
    """Canonical 6-language episode package enforcing cross-locale structural parity by construction."""

    model_config = ConfigDict(extra="forbid")

    story_key: str = Field(..., min_length=3)
    source_post_no: str = ""
    created_at: str = ""
    episode_number: int | None = Field(default=None, ge=1)
    cuts: list[GlobalCutSkeleton] = Field(..., min_length=4, max_length=7)
    locales: dict[LocaleCode, LocaleTranslation]

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_locale_keys(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("locales"), dict):
            locs = dict(data["locales"])
            if "ko_reddit" in locs and "ko" not in locs:
                locs["ko"] = locs.pop("ko_reddit")
                data = {**data, "locales": locs}
        return data

    @model_validator(mode="after")
    def _validate_parity(self) -> "GlobalEpisodeBundle":
        clean_key = self.story_key.strip()
        if not _STORY_KEY_RE.match(clean_key):
            raise ValueError(
                f"Invalid story_key {self.story_key!r}: use lowercase slug (e.g. 'forever_tank_pull_fail')."
            )
        self.story_key = clean_key

        indices = [c.cut_index for c in self.cuts]
        expected_indices = list(range(1, len(self.cuts) + 1))
        if indices != expected_indices:
            raise ValueError(f"cuts must have contiguous cut_index {expected_indices}, got {indices}.")

        if not any(c.wordless for c in self.cuts):
            raise ValueError("Bundle must include at least 1 silent close-up cut (`wordless=True`).")

        missing_locales = [code for code in GLOBAL_LOCALE_ORDER if code not in self.locales]
        if missing_locales:
            raise ValueError(f"Bundle must include all 6 global locales (missing: {missing_locales}).")

        speaking_keys = {str(c.cut_index) for c in self.cuts if not c.wordless}
        wordless_keys = {str(c.cut_index) for c in self.cuts if c.wordless}
        all_keys = speaking_keys | wordless_keys

        for code in GLOBAL_LOCALE_ORDER:
            loc_tr = self.locales[code]
            missing_dlg = sorted(speaking_keys - set(loc_tr.dialogues.keys()), key=int)
            if missing_dlg:
                raise ValueError(f"[{code}] missing dialogue for speaking cut(s): {missing_dlg}.")
            extra_dlg = sorted(set(loc_tr.dialogues.keys()) - speaking_keys, key=lambda x: (not x.isdigit(), x))
            if extra_dlg:
                raise ValueError(f"[{code}] unexpected dialogue key(s) (wordless or out of range): {extra_dlg}.")
            bad_tips = [k for k in loc_tr.tooltips if k not in all_keys]
            if bad_tips:
                raise ValueError(f"[{code}] tooltip cut index out of range: {bad_tips}.")

        return self

    def to_locale_scripts(self, episode_number: int) -> dict[str, EpisodeScript]:
        """Expand this bundle into 6 parity-locked `EpisodeScript` models."""
        scripts: dict[str, EpisodeScript] = {}
        post_no = self.source_post_no.strip() or self.story_key
        for code in GLOBAL_LOCALE_ORDER:
            loc_tr = self.locales[code]
            loc_cuts: list[ComicCut] = []
            for skel in self.cuts:
                key = str(skel.cut_index)
                tip = loc_tr.tooltips.get(key)
                loc_cuts.append(
                    ComicCut(
                        cut_index=skel.cut_index,
                        aspect_ratio=skel.aspect_ratio,
                        layout_slot=skel.layout_slot,
                        characters=list(skel.characters),
                        speaker=None if skel.wordless else skel.speaker,
                        dialogue=None if skel.wordless else loc_tr.dialogues[key],
                        wordless=skel.wordless,
                        visual_prompt=skel.visual_prompt,
                        tail_target=skel.tail_target,
                        bubble_side=None if skel.wordless else skel.bubble_side,
                        item_tooltip=tip,
                    )
                )
            scripts[code] = EpisodeScript(
                episode_number=episode_number,
                source_post_no=post_no,
                source_title=loc_tr.title.strip(),
                source_url="",
                subtitle=loc_tr.subtitle.strip(),
                cuts=loc_cuts,
            )
        return scripts

    def x_hooks_by_locale(self) -> dict[str, str]:
        return {code: self.locales[code].x_hook.strip() for code in GLOBAL_LOCALE_ORDER}


def load_global_bundle(bundle_path: Path) -> GlobalEpisodeBundle:
    path = Path(bundle_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Global episode bundle JSON not found: {path}")
    return GlobalEpisodeBundle.model_validate_json(path.read_text(encoding="utf-8"))


def next_global_episode_number(project_root: Path) -> int:
    """Return the next contiguous `#N` across all 6 global locales, asserting existing parity."""
    root = Path(project_root)
    counts: dict[str, int] = {}
    max_nums: dict[str, int] = {}
    for code in GLOBAL_LOCALE_ORDER:
        loc = GLOBAL_LOCALES[code]
        recs = load_global_episodes(root / "data" / loc.data_dir_name / "episodes.json")
        counts[code] = len(recs)
        max_nums[code] = max((r.episode_number for r in recs), default=0)

    if len(set(counts.values())) != 1 or len(set(max_nums.values())) != 1:
        raise ValueError(
            f"Global locale archives are out of sync (counts={counts}, max_nums={max_nums}). "
            "Fix parity before assigning a new episode number."
        )
    return max_nums["en"] + 1


def is_legacy_kr_source_id(source_post_no: str) -> bool:
    """Return True if `source_post_no` identifies a retired legacy Korean DCInside wowforever gallery post."""
    val = (source_post_no or "").strip()
    if not val:
        return False
    return bool(_LEGACY_KR_SOURCE_RE.match(val))


def collect_produced_global_source_ids(project_root: Path) -> set[str]:
    """Collect already-produced global `story_key` and normalized `source_post_no` aliases for scout dedup."""
    root = Path(project_root)
    seen: set[str] = set()
    en_json = root / "data" / "en" / "episodes.json"
    for rec in load_global_episodes(en_json):
        if rec.story_key:
            seen.update(expand_global_source_id_aliases(rec.story_key))
        sc_path = root / "data" / "en" / "episodes" / rec.episode_id / "script.json"
        if sc_path.exists():
            try:
                raw = json.loads(sc_path.read_text(encoding="utf-8"))
                post_no = str(raw.get("source_post_no") or "").strip()
                if post_no:
                    seen.update(expand_global_source_id_aliases(post_no))
            except Exception:
                pass
    return seen


def collect_existing_archive_digests(
    project_root: Path,
    *,
    exclude_story_key: str | None = None,
) -> list[tuple[str, str]]:
    """Collect compact `(label, bilingual_digest)` records of existing global episodes for topic-overlap guards."""
    root = Path(project_root)
    en_recs = load_global_episodes(root / "data" / "en" / "episodes.json")
    ko_recs = {r.episode_number: r for r in load_global_episodes(root / "data" / "ko" / "episodes.json")}
    digests: list[tuple[str, str]] = []
    skip_key = (exclude_story_key or "").strip()
    for rec in en_recs:
        if skip_key and rec.story_key == skip_key:
            continue
        ko = ko_recs.get(rec.episode_number)
        parts = [
            rec.story_key.replace("_", " "),
            rec.title,
            rec.subtitle,
            ko.title if ko else "",
            ko.subtitle if ko else "",
        ]
        digests.append((f"#{rec.episode_number:02d}:{rec.story_key}", " ".join(p for p in parts if p)))
    return digests


def _assert_fresh_overseas_source_policy(
    bundle: GlobalEpisodeBundle,
    *,
    project_root: Path,
    existing_records: list[Any],
    from_kr_ep: str | None = None,
    allow_legacy_kr: bool = False,
) -> None:
    """Block retired Korean DCInside gallery re-ports and duplicate source threads for brand-new global episodes."""
    if from_kr_ep and not allow_legacy_kr:
        raise ValueError(
            "Legacy Korean DCInside wowforever re-ports (`--from-kr`) are permanently retired for new global episodes. "
            "Pick a brand-new overseas forum / PTT story via `python -m wow_sloptoon.cli scout-global --fresh-only`."
        )

    is_existing_story = any(r.story_key == bundle.story_key for r in existing_records)
    if is_existing_story or allow_legacy_kr:
        return

    src_id = bundle.source_post_no.strip()
    if is_legacy_kr_source_id(src_id):
        raise ValueError(
            f"Legacy Korean gallery source_post_no {src_id!r} is permanently blocked for new global episodes. "
            "Scout a fresh overseas forum or PTT WOW thread via `cli scout-global --fresh-only` "
            "and store its canonical `source_id` (e.g. 'blizz_eu_de:...', 'ptt_wow_zh:...')."
        )

    if src_id:
        produced_ids = collect_produced_global_source_ids(project_root)
        if source_id_is_already_produced(src_id, produced_ids):
            raise ValueError(
                f"source_post_no {src_id!r} has already been produced in the global archive. "
                "Pick an unproduced overseas forum / PTT thread via `cli scout-global --fresh-only`."
            )


def _check_bundle_topic_overlap(bundle: GlobalEpisodeBundle, project_root: Path) -> list[str]:
    """Return human-readable warnings if a bundle's premise overlaps already-saturated archive themes."""
    digests = collect_existing_archive_digests(project_root, exclude_story_key=bundle.story_key)
    if not digests:
        return []
    title_parts = [bundle.story_key.replace("_", " ")]
    body_parts: list[str] = []
    for code in ("en", "ko"):
        loc_tr = bundle.locales.get(code)
        if loc_tr is not None:
            title_parts.append(loc_tr.title)
            title_parts.append(loc_tr.subtitle)
            body_parts.extend(loc_tr.dialogues.values())
    families, matched_eps = detect_archive_topic_overlap(
        title=" ".join(title_parts),
        body=" ".join(body_parts),
        existing_archive_digests=digests,
    )
    if not families:
        return []
    return [
        f"Archive topic overlap detected: families={families} already covered by {matched_eps}. "
        "Prefer a completely fresh non-overlapping overseas story."
    ]


def audit_bundle_scripts(bundle: GlobalEpisodeBundle, episode_number: int) -> dict[str, Any]:
    """Run `audit_global_script` across all 6 locales before drawing or composing."""
    scripts = bundle.to_locale_scripts(episode_number)
    errors: list[str] = []
    warnings: list[str] = []
    per_locale: dict[str, dict[str, Any]] = {}
    for code, sc in scripts.items():
        res = audit_global_script(sc, locale_code=code)
        per_locale[code] = res
        for err in res["errors"]:
            errors.append(f"[{code}] {err}")
        for warn in res["warnings"]:
            warnings.append(f"[{code}] {warn}")
    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "per_locale": per_locale,
        "scripts": scripts,
    }


def _discover_cut_files(raw_dir: Path, cut_count: int) -> dict[int, Path]:
    found: dict[int, Path] = {}
    missing: list[str] = []
    for idx in range(1, cut_count + 1):
        hit = None
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            cand = raw_dir / f"cut_{idx:02d}{ext}"
            if cand.exists():
                hit = cand
                break
        if hit is None:
            missing.append(f"cut_{idx:02d}.png")
        else:
            found[idx] = hit
    if missing:
        raise FileNotFoundError(f"Missing cut artwork in {raw_dir}: {', '.join(missing)}")
    return found


def _stage_flow_ref(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() != dst.resolve():
        shutil.copy2(src, dst)
    return dst.resolve()


def prep_global_cuts(
    bundle_path: Path,
    *,
    project_root: Path,
    anchor_path: Path | None = None,
    from_kr_ep: str | None = None,
    out_dir: Path | None = None,
    engine: ArtEngine = "builtin",
    allow_legacy_kr: bool = False,
) -> dict[str, Any]:
    """Audit all 6 scripts, enforce overseas fresh-source policy, and generate Dual-Master 3-Ref briefs/prompts.

    Defaults to `engine='builtin'` (Antigravity built-in `image-generator`, 0 API billing, strict
    Dual-Master 3-Ref SD canon consistency). Optional `engine='flow'` remains supported when explicitly
    requested alongside `cut_XX_flow_prompt.txt` and staged `flow_refs/`.
    Legacy Korean gallery re-ports (`from_kr_ep` / `kr_ep*` / `epNNN`) are blocked for brand-new episodes
    unless `allow_legacy_kr=True` is explicitly passed for maintenance.
    """
    if engine not in ("flow", "builtin"):
        raise ValueError(f"Unsupported art engine {engine!r}: choose 'flow' or 'builtin'.")
    root = Path(project_root).resolve()
    cfg = load_settings(project_root=root)
    bundle = load_global_bundle(bundle_path)
    en_existing = load_global_episodes(root / "data" / "en" / "episodes.json")
    _assert_fresh_overseas_source_policy(
        bundle,
        project_root=root,
        existing_records=en_existing,
        from_kr_ep=from_kr_ep,
        allow_legacy_kr=allow_legacy_kr,
    )
    ep_num = bundle.episode_number or next_global_episode_number(root)

    audit = audit_bundle_scripts(bundle, ep_num)
    if not audit["passed"]:
        raise ValueError("Global 6-locale pre-audit failed:\n  - " + "\n  - ".join(audit["errors"]))
    overlap_warnings = _check_bundle_topic_overlap(bundle, root)
    all_warnings = list(audit["warnings"]) + overlap_warnings

    en_script: EpisodeScript = audit["scripts"]["en"]
    ep_tag = f"en{ep_num:03d}"

    # Path B: Zero-redraw lossless extraction from an existing Korean `/` episode
    if from_kr_ep:
        from wow_sloptoon.en_edition import extract_clean_cuts_from_episode

        kr_id = from_kr_ep.strip().lower()
        if kr_id.isdigit():
            kr_id = f"ep{int(kr_id):03d}"
        kr_dir = root / "data" / "episodes" / kr_id
        clean_out = Path(out_dir).expanduser().resolve() if out_dir else (root / "data" / "en" / "_clean_cuts" / kr_id)
        extracted = extract_clean_cuts_from_episode(kr_dir, clean_out)
        if len(extracted) != len(bundle.cuts):
            raise ValueError(
                f"KR episode {kr_id} extracted {len(extracted)} cuts, but bundle defines {len(bundle.cuts)} cuts."
            )
        return {
            "mode": "kr_port",
            "engine": engine,
            "story_key": bundle.story_key,
            "episode_number": ep_num,
            "kr_episode_id": kr_id,
            "raw_dir": str(clean_out),
            "cut_paths": {str(k): str(v) for k, v in sorted(extracted.items())},
            "topic_overlap_warnings": overlap_warnings,
            "warnings": all_warnings,
        }

    # Path A: Fresh Dual-Master 3-Ref SD image generation (built-in image-generator default + optional flow)
    raw_dir = Path(out_dir).expanduser().resolve() if out_dir else (root / "data" / "raw_cuts" / ep_tag)
    raw_dir.mkdir(parents=True, exist_ok=True)
    ref2_dir = root / "data" / "raw_cuts" / "_new_refs" / "ref2"
    ref2_dir.mkdir(parents=True, exist_ok=True)
    flow_refs_dir = raw_dir / "flow_refs"
    flow_refs_dir.mkdir(parents=True, exist_ok=True)

    resolved_anchor: Path | None = None
    if anchor_path is not None:
        resolved_anchor = Path(anchor_path).expanduser().resolve()
        if not resolved_anchor.exists():
            raise FileNotFoundError(f"Stage 1 cut_01 anchor not found: {resolved_anchor}")

    stage = 2 if resolved_anchor is not None else 1
    target_cuts = [c for c in en_script.cuts if (c.cut_index == 1 if stage == 1 else c.cut_index >= 2)]
    briefs: list[dict[str, Any]] = []
    flow_upload_files: list[str] = []
    seen_uploads: set[str] = set()

    def _record_upload(staged: Path) -> str:
        s = str(staged)
        if s not in seen_uploads:
            seen_uploads.add(s)
            flow_upload_files.append(s)
        return s

    for cut in target_cuts:
        ref2_out = ref2_dir / f"{ep_tag}_cut_{cut.cut_index:02d}_ref2.jpg"
        built_ref2 = build_cut_cast_ref_sheet(
            cut.characters,
            cfg.turnarounds_dir,
            ref2_out,
            include_companions=not cut.wordless,
        )
        if built_ref2 is None:
            raise ValueError(f"Could not build Ref 2 combo sheet for cut #{cut.cut_index} ({cut.characters}).")

        stage_anchor = resolved_anchor if stage == 2 else None
        flow_prompt_text, ref_paths = build_flow_cut_prompt(
            cut,
            ep_tag,
            built_ref2,
            episode_anchor_path=stage_anchor,
            settings=cfg,
        )
        brief_text, _ = build_builtin_cut_brief(
            cut,
            ep_tag,
            built_ref2,
            episode_anchor_path=stage_anchor,
            settings=cfg,
            filename_prefix=f"{ep_tag}_{bundle.story_key}_cut_{cut.cut_index:02d}",
        )

        # Stage clean ASCII filenames in `flow_refs/` for zero-friction Google Flow upload
        ref1_src, ref2_src, ref3_src = ref_paths
        staged_ref1 = _stage_flow_ref(ref1_src, flow_refs_dir / f"01_{ref1_src.name}")
        staged_ref2 = _stage_flow_ref(ref2_src, flow_refs_dir / f"cut_{cut.cut_index:02d}_ref2{ref2_src.suffix}")
        if stage == 2:
            staged_ref3 = _stage_flow_ref(ref3_src, flow_refs_dir / f"03_cut_01_anchor{ref3_src.suffix}")
        else:
            staged_ref3 = _stage_flow_ref(ref3_src, flow_refs_dir / f"02_{ref3_src.name}")

        staged_cut_refs = [
            _record_upload(staged_ref1),
            _record_upload(staged_ref2),
            _record_upload(staged_ref3),
        ]

        flow_prompt_file = raw_dir / f"cut_{cut.cut_index:02d}_flow_prompt.txt"
        flow_prompt_file.write_text(flow_prompt_text + "\n", encoding="utf-8")
        brief_file = raw_dir / f"cut_{cut.cut_index:02d}_brief.txt"
        brief_file.write_text(brief_text + "\n", encoding="utf-8")
        briefs.append(
            {
                "cut_index": cut.cut_index,
                "aspect_ratio": cut.aspect_ratio,
                "wordless": cut.wordless,
                "ref2_path": str(built_ref2.resolve()),
                "refs": [str(p) for p in ref_paths],
                "flow_refs": staged_cut_refs,
                "flow_prompt_file": str(flow_prompt_file),
                "flow_prompt": flow_prompt_text,
                "brief_file": str(brief_file),
                "brief": brief_text,
            }
        )

    batches = [briefs[i : i + 3] for i in range(0, len(briefs), 3)]
    return {
        "mode": "fresh_draw",
        "engine": engine,
        "stage": stage,
        "story_key": bundle.story_key,
        "episode_number": ep_num,
        "episode_tag": ep_tag,
        "raw_dir": str(raw_dir),
        "flow_refs_dir": str(flow_refs_dir),
        "flow_upload_files": flow_upload_files,
        "anchor_path": str(resolved_anchor) if resolved_anchor else None,
        "briefs": briefs,
        "parallel_batch_cut_indices": [[b["cut_index"] for b in batch] for batch in batches],
        "topic_overlap_warnings": overlap_warnings,
        "warnings": all_warnings,
    }


def publish_global_bundle(
    bundle_path: Path,
    *,
    raw_dir: Path,
    project_root: Path,
    episode_number: int | None = None,
    overwrite: bool = False,
    rebuild_x_kit: bool = True,
    rebuild_site: bool = True,
    allow_legacy_kr: bool = False,
) -> dict[str, Any]:
    """Atomically compose all 6 locales from `bundle.json` + `raw_dir`, refresh X kit & rebuild `site/`."""
    from wow_sloptoon import site_builder

    root = Path(project_root).resolve()
    cfg = load_settings(project_root=root)
    bundle = load_global_bundle(bundle_path)
    en_existing = load_global_episodes(root / "data" / "en" / "episodes.json")

    dup = next((r for r in en_existing if r.story_key == bundle.story_key), None)
    if dup is not None and not overwrite:
        raise ValueError(
            f"story_key {bundle.story_key!r} is already published as {dup.episode_id} (#{dup.episode_number}). "
            "Pass --overwrite to intentionally replace it."
        )

    _assert_fresh_overseas_source_policy(
        bundle,
        project_root=root,
        existing_records=en_existing,
        allow_legacy_kr=allow_legacy_kr,
    )

    if episode_number is not None:
        ep_num = episode_number
    elif dup is not None and overwrite:
        ep_num = dup.episode_number
    elif bundle.episode_number is not None:
        ep_num = bundle.episode_number
    else:
        ep_num = next_global_episode_number(root)

    if not overwrite:
        expected_next = next_global_episode_number(root)
        if ep_num != expected_next:
            raise ValueError(
                f"Episode number {ep_num} would break contiguous 1..N global sequence (expected {expected_next}). "
                "Omit --episode-number or pass --overwrite for an existing episode."
            )

    raw_cut_paths = _discover_cut_files(Path(raw_dir).expanduser().resolve(), len(bundle.cuts))
    scripts_by_locale = bundle.to_locale_scripts(ep_num)
    created_at = bundle.created_at.strip() or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    records = compose_multilingual_episode(
        raw_cut_paths,
        scripts_by_locale,
        project_root=root,
        story_key=bundle.story_key,
        subreddit="",
        created_at=created_at,
        x_hooks_by_locale=bundle.x_hooks_by_locale(),
        audit_scripts=True,
        allow_partial=False,
        compact_jpg_pages=True,
    )

    x_kits: dict[str, str] = {}
    if rebuild_x_kit:
        x_kits = {k: str(v) for k, v in build_all_locale_x_kits(root).items()}

    site_index: str | None = None
    site_mb: float | None = None
    if rebuild_site:
        built = site_builder.build_static_site(
            cfg.episodes_json,
            cfg.site_dir,
            cfg.assets_dir,
            archive_base_url=cfg.archive_base_url,
        )
        site_index = str(built)
        site_bytes = sum(p.stat().st_size for p in cfg.site_dir.rglob("*") if p.is_file())
        site_mb = round(site_bytes / (1024 * 1024), 1)

    return {
        "story_key": bundle.story_key,
        "episode_number": ep_num,
        "episodes": {code: rec.episode_id for code, rec in records.items()},
        "x_kits": x_kits,
        "site_index": site_index,
        "site_size_mb": site_mb,
        "pages_headroom_mb": round(1024.0 - site_mb, 1) if site_mb is not None else None,
    }
