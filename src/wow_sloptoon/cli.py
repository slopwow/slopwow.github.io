"""Command-line interface (`sloptoon`) for the WOW Forever Sloptoon pipeline.

Clean site-only archive pipeline supporting:
- Global 6-language (`SlopWowToon`): `scout-global`, `prep-cuts`, `publish-global`
- Legacy KR `/` DC archive: `scout`, `generate`, `compose`, `watermark`
- Shared build/deploy: `build-site`, `autopilot`
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from wow_sloptoon.artist import generate_episode_cuts, resolve_image_model
from wow_sloptoon.cast import canonical_cast_name
from wow_sloptoon.config import (
    DEFAULT_TEXT_MODEL,
    PAID_API_OPT_IN_ENV,
    SUPPORTED_IMAGE_MODELS,
    Settings,
    is_paid_api_opted_in,
    load_settings,
)
from wow_sloptoon.models import EpisodeRecord, EpisodeScript, GalleryPost
from wow_sloptoon.scout import GalleryAccessBlockedError, GalleryScout, build_post_url
from wow_sloptoon.writer import (
    audit_script_quality,
    build_dry_run_script,
    generate_episode_script,
    script_to_pretty_json,
)


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def load_episode_records(episodes_json: Path) -> list[EpisodeRecord]:
    """Load `EpisodeRecord` entries from `data/episodes.json` (array or `{"episodes": [...]}`)."""
    if not episodes_json.exists():
        return []
    raw = json.loads(episodes_json.read_text(encoding="utf-8"))
    items = raw.get("episodes", []) if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return []
    return [EpisodeRecord.model_validate(item) for item in items]


def save_episode_records(episodes_json: Path, records: list[EpisodeRecord]) -> None:
    """Persist `EpisodeRecord` entries as a top-level UTF-8 JSON array."""
    episodes_json.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(records, key=lambda r: r.episode_number)
    payload = [record.model_dump(mode="json") for record in ordered]
    episodes_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _normalize_episode_id(raw_id: str) -> str:
    key = raw_id.strip().lower()
    if key.isdigit():
        return f"ep{int(key):03d}"
    return key


def _next_episode_number(records: Sequence[EpisodeRecord]) -> int:
    if not records:
        return 1
    return max(r.episode_number for r in records) + 1


def _to_project_rel(path: Path, project_root: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _resolve_episode_asset(rel_path: str, settings: Settings) -> Path:
    raw = Path(rel_path)
    if raw.is_absolute() and raw.exists():
        return raw
    for base in (settings.project_root, settings.data_dir, settings.site_dir):
        candidate = base / raw
        if candidate.exists():
            return candidate
    return settings.project_root / raw


def _find_episode_record(records: Sequence[EpisodeRecord], episode_id: str) -> EpisodeRecord | None:
    key = _normalize_episode_id(episode_id)
    for record in records:
        if record.episode_id.strip().lower() == key:
            return record
    return None


def _collect_cast_used(script: EpisodeScript) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for cut in script.cuts:
        for name in cut.characters:
            canon = canonical_cast_name(name)
            if canon not in seen:
                seen.add(canon)
                ordered.append(canon)
    return ordered


def _run_build_site(settings: Settings) -> Path:
    from wow_sloptoon import site_builder

    return site_builder.build_static_site(
        settings.episodes_json,
        settings.site_dir,
        settings.assets_dir,
        archive_base_url=settings.archive_base_url,
    )


def _persist_episode_metadata(
    script: EpisodeScript,
    composed: object,
    *,
    ep_id: str,
    ep_dir: Path,
    settings: Settings,
    preserve_created_at: str | None = None,
) -> EpisodeRecord:
    """Write `script.json`, `record.json`, and `data/episodes.json` with 100% identical metadata."""
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "script.json").write_text(script_to_pretty_json(script) + "\n", encoding="utf-8")

    created_at = (
        preserve_created_at
        or datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    )
    thumb_path = getattr(composed, "thumb_path")
    full_path = getattr(composed, "full_image_path")
    page_paths = getattr(composed, "page_paths")

    record = EpisodeRecord(
        episode_id=ep_id,
        episode_number=script.episode_number,
        title=script.source_title,
        subtitle=script.subtitle,
        source_post_no=script.source_post_no,
        source_url=script.source_url,
        created_at=created_at,
        cut_count=len(script.cuts),
        cast_used=_collect_cast_used(script),
        full_image_rel=_to_project_rel(full_path, settings.project_root),
        thumb_image_rel=_to_project_rel(thumb_path, settings.project_root),
        page_images_rel=[
            _to_project_rel(p, settings.project_root) for p in page_paths
        ],
    )

    # Save identical record payload to both `ep_dir/record.json` and `data/episodes.json`
    (ep_dir / "record.json").write_text(
        json.dumps(record.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    records = load_episode_records(settings.episodes_json)
    updated = [r for r in records if r.episode_id != record.episode_id]
    updated.append(record)
    save_episode_records(settings.episodes_json, updated)
    return record


def _check_script_quality_gate(
    script: EpisodeScript,
    *,
    locale_code: str | None = None,
) -> dict[str, object]:
    """Run locale-aware `audit_global_script` (when `locale_code` set) or `audit_script_quality`."""
    if locale_code:
        from wow_sloptoon.global_culture import audit_global_script

        audit = audit_global_script(script, locale_code=locale_code)
    else:
        audit = audit_script_quality(script)
    for warn in audit.get("warnings", []):
        print(f"  [SCRIPT WARN] {warn}", file=sys.stderr)
    if not audit.get("passed", False):
        print("[SCRIPT GATE FAILED] Quality audit errors:", file=sys.stderr)
        for err in audit.get("errors", []):
            print(f"  - {err}", file=sys.stderr)
    return audit


def _discover_raw_cut_paths(script: EpisodeScript, raw_dir: Path) -> dict[int, Path]:
    """Locate raw cut image files inside `raw_dir` for all cuts in `script`."""
    found: dict[int, Path] = {}
    exts = (".png", ".jpg", ".jpeg", ".webp")
    ordered_cuts = sorted(script.cuts, key=lambda c: c.cut_index)
    for pos, cut in enumerate(ordered_cuts, start=1):
        matched: Path | None = None
        for idx_val in dict.fromkeys((cut.cut_index, pos)):
            stems = (f"cut_{idx_val:02d}", f"cut_{idx_val}", f"raw_cut_{idx_val:02d}", f"raw_cut_{idx_val}")
            for stem in stems:
                for ext in exts:
                    cand = raw_dir / f"{stem}{ext}"
                    if cand.exists() and cand.is_file():
                        matched = cand
                        break
                if matched is not None:
                    break
            if matched is not None:
                break
        if matched is None:
            raise FileNotFoundError(
                f"Missing raw cut image for cut {cut.cut_index} in {raw_dir} "
                f"(expected cut_{cut.cut_index:02d}.png/.jpg)"
            )
        found[cut.cut_index] = matched
    return found


def _render_and_compose_script(
    script: EpisodeScript,
    *,
    settings: Settings,
    image_model: str | None = None,
    max_workers: int = 3,
    skip_site: bool = False,
) -> EpisodeRecord:
    from wow_sloptoon import composer

    ep_id = f"ep{script.episode_number:03d}"
    ep_dir = settings.episodes_dir / ep_id
    raw_cuts_dir = settings.data_dir / "raw_cuts" / ep_id
    resolved_image_model = resolve_image_model(image_model, settings)

    print(
        f"[2/4] Generating {len(script.cuts)} 2~2.5-head SD cuts "
        f"(model={resolved_image_model}, workers={max_workers})..."
    )
    raw_cut_paths = generate_episode_cuts(
        script,
        raw_cuts_dir,
        settings=settings,
        model=resolved_image_model,
        max_workers=max(1, int(max_workers)),
    )

    print(f"[3/4] Composing speech bubbles, tooltips & watermark CTA into {ep_dir}...")
    composed = composer.compose_episode(
        script,
        raw_cut_paths,
        ep_dir,
        watermark_url=settings.archive_base_url,
    )

    audit = composed.audit_report
    ratios = [c.get("art_height_ratio", 0.0) for c in audit.get("cuts", [])]
    min_ratio = min(ratios) if ratios else 0.0
    print(
        f"  Compose audit: passed={audit['passed']}, overlap_px={audit['total_overlap_px']}, "
        f"tooltip_overlap_px={audit.get('total_tooltip_overlap_px', 0)}, "
        f"min_art_height_ratio={min_ratio:.2%}"
    )

    existing = _find_episode_record(load_episode_records(settings.episodes_json), ep_id)
    record = _persist_episode_metadata(
        script,
        composed,
        ep_id=ep_id,
        ep_dir=ep_dir,
        settings=settings,
        preserve_created_at=existing.created_at if existing else None,
    )

    if not skip_site:
        print("[4/4] Rebuilding static web archive...")
        built = _run_build_site(settings)
        print(f"Archive rebuilt at: {built}")
    else:
        print("[4/4] Skipped static site rebuild (--skip-site).")

    print(f"Done! Created {record.episode_id}: {record.title}")
    print(f"  Full image : {record.full_image_rel}")
    print(f"  Thumbnail  : {record.thumb_image_rel}")
    print(f"  Pages      : {len(record.page_images_rel)} ({record.cut_count} cuts)")
    return record


def _generate_for_post(
    post: GalleryPost,
    *,
    settings: Settings,
    episode_number: int | None = None,
    dry_run: bool = False,
    text_model: str | None = None,
    image_model: str | None = None,
    max_workers: int = 3,
    skip_site: bool = False,
) -> EpisodeRecord | EpisodeScript:
    records = load_episode_records(settings.episodes_json)
    ep_num = episode_number or _next_episode_number(records)
    ep_id = f"ep{ep_num:03d}"

    if dry_run:
        script = build_dry_run_script(post, episode_number=ep_num)
        audit = _check_script_quality_gate(script)
        print(
            f"[DRY-RUN] Preview script for {ep_id} (source #{post.post_no}, "
            f"{len(script.cuts)} cuts, audit_passed={audit.get('passed')}):"
        )
        print(script_to_pretty_json(script))
        return script

    resolved_text_model = text_model or settings.text_model or DEFAULT_TEXT_MODEL
    print(
        f"[1/4] Writing script for {ep_id} from #{post.post_no} "
        f"(model={resolved_text_model})..."
    )
    script = generate_episode_script(
        post,
        episode_number=ep_num,
        settings=settings,
        model=resolved_text_model,
    )
    audit = _check_script_quality_gate(script)
    if not audit.get("passed", False):
        raise RuntimeError(
            f"Script quality gate failed for {ep_id} (#{post.post_no}): "
            + "; ".join(str(e) for e in audit.get("errors", []))
        )

    return _render_and_compose_script(
        script,
        settings=settings,
        image_model=image_model,
        max_workers=max_workers,
        skip_site=skip_site,
    )


def _has_real_gemini_api_key(settings: Settings) -> bool:
    key = (settings.gemini_api_key or "").strip()
    if not key:
        return False
    return key.lower() not in {"your-gemini-api-key-here", "changeme", "placeholder"}


def _run_deploy_pages_script(settings: Settings) -> int:
    deploy_script = settings.project_root / "deploy-pages.ps1"
    if not deploy_script.exists():
        print(f"[WARN] deploy-pages.ps1 not found at {deploy_script}; skipping deploy.", file=sys.stderr)
        return 1

    ps_exe = shutil.which("pwsh") or shutil.which("powershell")
    if not ps_exe:
        print("[ERROR] PowerShell executable (pwsh/powershell) not found for --deploy.", file=sys.stderr)
        return 1

    print(f"[autopilot] Deploying static archive via {deploy_script} -SkipBuild ...")
    proc = subprocess.run(
        [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(deploy_script), "-SkipBuild"],
        cwd=str(settings.project_root),
        check=False,
    )
    return int(proc.returncode)


def cmd_scout_global(args: argparse.Namespace, settings: Settings) -> int:
    from wow_sloptoon.global_scout import (
        GlobalCommunityScout,
        GlobalScoutReport,
        load_posts_from_json,
        rank_global_stories,
    )
    from wow_sloptoon.global_workflow import collect_produced_global_source_ids

    existing_ids = collect_produced_global_source_ids(settings.project_root)

    if args.from_json:
        json_path = Path(args.from_json).expanduser().resolve()
        if not json_path.exists():
            print(f"[ERROR] JSON input not found: {json_path}", file=sys.stderr)
            return 1
        posts = load_posts_from_json(json_path)
        ranked = rank_global_stories(
            posts,
            existing_source_ids=existing_ids,
            include_skipped=args.include_skipped,
        )[: max(1, args.limit)]
        report = GlobalScoutReport(candidates=ranked, scanned_sources=[str(json_path.name)])
    else:
        cultures = [c.strip() for c in args.cultures.split(",") if c.strip()] if args.cultures else None
        source_ids = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else None
        scout = GlobalCommunityScout()
        report = scout.scout_sources(
            cultures=cultures,
            source_ids=source_ids,
            existing_source_ids=existing_ids,
            limit_total=args.limit,
            enrich_top_per_source=0 if args.no_body else 5,
            include_skipped=args.include_skipped,
        )

    if args.json:
        print(json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2))
        return 0

    print(
        f"Global WoW Story Scout: {len(report.candidates)} candidate(s) from "
        f"{len(report.scanned_sources)} source(s)"
        + (f" ({len(report.blocked_sources)} blocked)" if report.blocked_sources else "")
        + (f" ({len(report.failed_sources)} failed)" if report.failed_sources else "")
    )
    if report.blocked_sources:
        for sid, reason in report.blocked_sources.items():
            print(f"  [SKIP-BLOCKED] {sid}: {reason}")
    if report.failed_sources:
        for sid, reason in report.failed_sources.items():
            print(f"  [SKIP-FAILED] {sid}: {reason}")
    for rank, cand in enumerate(report.candidates, start=1):
        p = cand.post
        ev = cand.evaluation
        themes = ",".join(ev.universal_themes) or "-"
        print(
            f"  {rank:2d}. [{ev.verdict:9s} {ev.total_score:5.1f}] [{p.culture_code}] "
            f"({p.community}) {p.title}"
        )
        print(f"      themes={themes} | likes={p.likes} replies={p.comments_count} | {p.url}")
    return 0


def cmd_scout(args: argparse.Namespace, settings: Settings) -> int:
    existing = {r.source_post_no for r in load_episode_records(settings.episodes_json)}
    scout = GalleryScout(gallery_id=settings.gallery_id)
    candidates = scout.scout_candidates(
        existing_post_nos=existing,
        pages=args.pages,
        limit=args.limit,
        fetch_bodies_for_top=0 if args.no_body else min(5, args.limit),
    )

    if args.json:
        payload = [
            {"score": score, "post": post.model_dump(mode="json")}
            for post, score in candidates
        ]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if not candidates:
        print("No unproduced recommend posts found.")
        return 0

    print(f"Top {len(candidates)} unproduced recommend candidates ({settings.gallery_id}):")
    for rank, (post, score) in enumerate(candidates, start=1):
        print(
            f"  {rank:2d}. [score={score:6.2f}] #{post.post_no} "
            f"(추천 {post.recommends} / 댓글 {post.comments_count}) {post.title}"
        )
        print(f"      {post.url}")
    return 0


def cmd_generate(args: argparse.Namespace, settings: Settings) -> int:
    if args.from_script:
        script_path = Path(args.from_script).expanduser().resolve()
        if not script_path.exists():
            print(f"[ERROR] Script JSON not found: {script_path}", file=sys.stderr)
            return 1
        script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
        if args.episode_number is not None:
            script = script.model_copy(update={"episode_number": args.episode_number})
        audit = _check_script_quality_gate(script, locale_code=getattr(args, "locale", None))
        if args.dry_run:
            print(
                f"[DRY-RUN] Loaded script from {script_path} "
                f"(ep{script.episode_number:03d}, {len(script.cuts)} cuts, audit_passed={audit.get('passed')}):"
            )
            print(script_to_pretty_json(script))
            return 0 if audit.get("passed", False) else 1
        if not audit.get("passed", False):
            return 1
        if getattr(args, "locale", None):
            print(
                "[ERROR] `--locale` is for `--dry-run` auditing only. "
                "For 6-language global episodes, use `cli prep-cuts` + `cli publish-global`.",
                file=sys.stderr,
            )
            return 1
        _render_and_compose_script(
            script,
            settings=settings,
            image_model=args.image_model,
            max_workers=args.max_workers,
            skip_site=args.skip_site,
        )
        return 0

    scout = GalleryScout(gallery_id=settings.gallery_id)
    if args.post_no:
        post_no = str(args.post_no).strip()
        try:
            post = scout.fetch_post_detail(post_no)
        except Exception as exc:
            if args.dry_run:
                print(
                    f"[WARN] Could not fetch #{post_no} live ({exc}); "
                    "using offline placeholder post for --dry-run.",
                    file=sys.stderr,
                )
                post = GalleryPost(
                    post_no=post_no,
                    title=f"포에버갤 개념글 #{post_no}",
                    url=build_post_url(post_no, gallery_id=settings.gallery_id),
                    author="포에버갤러",
                    date_str=datetime.now().strftime("%Y-%m-%d"),
                    body="던전 파티 상황극 드라이런 프리뷰 테스트입니다.",
                )
            else:
                raise
    else:
        existing = {r.source_post_no for r in load_episode_records(settings.episodes_json)}
        candidates = scout.scout_candidates(
            existing_post_nos=existing,
            pages=args.pages,
            limit=5,
            fetch_bodies_for_top=5,
        )
        if not candidates:
            print("No unproduced recommend candidates available to generate.")
            return 1
        post, score = candidates[0]
        if not post.body:
            post = scout.fetch_post_detail(post.post_no, base_post=post)
        print(f"Selected top candidate #{post.post_no} (score={score:.2f}): {post.title}")

    _generate_for_post(
        post,
        settings=settings,
        episode_number=args.episode_number,
        dry_run=args.dry_run,
        text_model=args.text_model,
        image_model=args.image_model,
        max_workers=args.max_workers,
        skip_site=args.skip_site,
    )
    return 0


def cmd_compose(args: argparse.Namespace, settings: Settings) -> int:
    from wow_sloptoon import composer

    ep_id = _normalize_episode_id(args.episode_id)
    if not ep_id.startswith("ep"):
        print(
            f"[ERROR] `cli compose` is strictly for Korean `/` episodes (`epXXX`), got {ep_id!r}. "
            "Use `cli publish-global <bundle.json> --raw-dir <dir>` for global 6-language editions.",
            file=sys.stderr,
        )
        return 1
    ep_dir = (
        Path(args.output_dir).expanduser().resolve()
        if args.output_dir
        else (settings.episodes_dir / ep_id)
    )
    script_path = (
        Path(args.script).expanduser().resolve()
        if args.script
        else (ep_dir / "script.json")
    )
    raw_dir = (
        Path(args.raw_dir).expanduser().resolve()
        if args.raw_dir
        else (settings.data_dir / "raw_cuts" / ep_id)
    )

    if not script_path.exists():
        print(f"[ERROR] script.json not found for {ep_id}: {script_path}", file=sys.stderr)
        return 1
    if not raw_dir.exists():
        print(f"[ERROR] raw_cuts directory not found for {ep_id}: {raw_dir}", file=sys.stderr)
        return 1

    script = EpisodeScript.model_validate_json(script_path.read_text(encoding="utf-8"))
    raw_cut_paths = _discover_raw_cut_paths(script, raw_dir)

    wm_url = None if args.no_watermark else settings.archive_base_url
    composed = composer.compose_episode(
        script,
        raw_cut_paths,
        ep_dir,
        watermark_url=wm_url,
    )

    existing = _find_episode_record(load_episode_records(settings.episodes_json), ep_id)
    record = _persist_episode_metadata(
        script,
        composed,
        ep_id=ep_id,
        ep_dir=ep_dir,
        settings=settings,
        preserve_created_at=existing.created_at if existing else None,
    )

    audit = composed.audit_report
    ratios = [c.get("art_height_ratio", 0.0) for c in audit.get("cuts", [])]
    min_ratio = min(ratios) if ratios else 0.0
    print(
        f"[OK] Composed {record.episode_id} ({record.cut_count} cuts, {len(record.page_images_rel)} pages): "
        f"passed={audit['passed']}, overlap_px={audit['total_overlap_px']}, "
        f"tooltip_overlap_px={audit.get('total_tooltip_overlap_px', 0)}, "
        f"min_art_height_ratio={min_ratio:.2%}"
    )

    if not args.skip_site:
        built = _run_build_site(settings)
        print(f"Archive rebuilt at: {built}")

    return 0 if audit["passed"] else 1


def cmd_prep_cuts(args: argparse.Namespace, settings: Settings) -> int:
    from wow_sloptoon.global_workflow import prep_global_cuts

    res = prep_global_cuts(
        args.bundle,
        project_root=settings.project_root,
        anchor_path=args.anchor,
        from_kr_ep=args.from_kr,
        out_dir=args.out_dir,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if res["mode"] == "kr_port":
        print(f"[OK] Extracted {len(res['cut_paths'])} clean cuts from {res['kr_episode_id']} -> {res['raw_dir']}")
    else:
        print(
            f"[OK] Stage {res['stage']} briefs ready for #{res['episode_number']:02d} ({res['story_key']}) -> {res['raw_dir']} "
            f"| batches={res['parallel_batch_cut_indices']}"
        )
        for item in res["briefs"]:
            print(f"  cut_{item['cut_index']:02d} ({item['aspect_ratio']}): {item['brief_file']}")
    return 0


def cmd_publish_global(args: argparse.Namespace, settings: Settings) -> int:
    from wow_sloptoon.global_workflow import publish_global_bundle

    res = publish_global_bundle(
        args.bundle,
        raw_dir=args.raw_dir,
        project_root=settings.project_root,
        episode_number=args.episode_number,
        overwrite=args.overwrite,
        rebuild_x_kit=not args.skip_x_kit,
        rebuild_site=not args.skip_site,
    )
    if getattr(args, "post_x", False):
        from wow_sloptoon.x_publisher import publish_pending_to_x

        en_ep_id = res["episodes"].get("en")
        x_res = publish_pending_to_x(
            settings.project_root,
            backend=getattr(args, "x_backend", "auto"),
            episode_ids=[en_ep_id] if en_ep_id else None,
        )
        res["x_published"] = x_res
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    eps = ", ".join(f"{k}={v}" for k, v in res["episodes"].items())
    print(f"[OK] Published #{res['episode_number']:02d} ({res['story_key']}): {eps}")
    if res["site_size_mb"] is not None:
        print(f"  site/ size: {res['site_size_mb']} MB (Pages 1 GB headroom: {res['pages_headroom_mb']} MB)")
    if res.get("x_published"):
        for xr in res["x_published"]:
            print(f"  [X OK] {xr['episode_id']}: {xr.get('tweet_url', '')}")
    return 0


def cmd_publish_x(args: argparse.Namespace, settings: Settings) -> int:
    from wow_sloptoon.en_edition import load_en_episodes
    from wow_sloptoon.x_publisher import (
        build_x_promo_image_payload,
        build_x_promo_meme_payload,
        has_x_api_credentials,
        pending_x_episodes,
        post_via_cdp,
        post_via_x_api,
        publish_pending_to_x,
        record_published_x_episode,
    )

    if args.record:
        ep_id, tweet_url = args.record
        entry = record_published_x_episode(
            settings.project_root,
            ep_id,
            tweet_url,
            method=args.method,
            kind=args.kind,
        )
        if args.json:
            print(json.dumps({"episode_id": ep_id, **entry}, ensure_ascii=False, indent=2))
        else:
            print(f"[OK] Recorded X post ({entry['kind']}) {ep_id} -> {entry['tweet_url']}")
        return 0

    if args.promo_image or args.promo_cut:
        if not args.episode:
            print("[ERROR] --promo-image / --promo-cut requires --episode <enNNN>.", file=sys.stderr)
            return 1
        target_id = args.episode.split(",")[0].strip()
        records = load_en_episodes(settings.project_root / "data" / "en" / "episodes.json")
        ep = next((r for r in records if r.episode_id == target_id), None)
        if ep is None:
            print(f"[ERROR] English episode not found: {target_id}", file=sys.stderr)
            return 1
        if args.promo_image:
            payload = build_x_promo_image_payload(
                ep,
                image_path=args.promo_image,
                tweet_text=args.tweet_text or "",
                caption=args.caption or "",
                kind=args.kind or "promo_meme",
            )
        else:
            if not (args.caption or "").strip():
                print("[ERROR] --promo-cut requires --caption '<meme caption>'.", file=sys.stderr)
                return 1
            payload = build_x_promo_meme_payload(
                settings.project_root,
                ep,
                cut_image_path=args.promo_cut,
                caption=args.caption,
                tweet_text=args.tweet_text or "",
            )
        if args.render_only or args.dry_run or args.queue_json:
            if args.queue_json or args.json or args.render_only:
                print(json.dumps(payload.to_dict(), ensure_ascii=False, indent=2))
            else:
                print(
                    f"[PROMO READY] {payload.episode_id} ({payload.kind}, {payload.weighted_chars}/280 chars): "
                    f"{payload.image_paths[0]}"
                )
            return 0
        chosen = ("api" if has_x_api_credentials() else "cdp") if args.backend == "auto" else args.backend
        tweet_url = (
            post_via_x_api(payload)
            if chosen == "api"
            else post_via_cdp(payload, cdp_url=args.cdp_url)
        )
        entry = record_published_x_episode(
            settings.project_root,
            payload.episode_id,
            tweet_url,
            episode_number=payload.episode_number,
            title=payload.title,
            method=chosen,
            kind=payload.kind,
        )
        if args.json:
            print(json.dumps({"episode_id": payload.episode_id, **entry}, ensure_ascii=False, indent=2))
        else:
            print(f"[X PROMO OK] {payload.episode_id} -> {entry['tweet_url']}")
        return 0

    ep_ids = [e.strip() for e in args.episode.split(",") if e.strip()] if args.episode else None
    if args.queue_json or args.dry_run:
        queue = pending_x_episodes(settings.project_root, episode_ids=ep_ids)
        if args.limit is not None and args.limit >= 0:
            queue = queue[: args.limit]
        if args.queue_json or args.json:
            print(json.dumps([q.to_dict() for q in queue], ensure_ascii=False, indent=2))
            return 0
        if not queue:
            print("[OK] All English episodes are already published to @slopwowtoon.")
            return 0
        print(f"[DRY-RUN] {len(queue)} pending episode(s) for @slopwowtoon:")
        for q in queue:
            print(f"  - {q.episode_id} (EP.{q.episode_number:02d}, {q.weighted_chars}/280 chars, {len(q.image_paths)} imgs): {q.title}")
        return 0

    posted = publish_pending_to_x(
        settings.project_root,
        backend=args.backend,
        episode_ids=ep_ids,
        limit=args.limit,
        delay_seconds=args.delay,
        cdp_url=args.cdp_url,
    )
    if args.json:
        print(json.dumps(posted, ensure_ascii=False, indent=2))
        return 0
    if not posted:
        print("[OK] No pending episodes to post to @slopwowtoon.")
        return 0
    for item in posted:
        print(f"[X OK] {item['episode_id']} -> {item['tweet_url']}")
    return 0


def cmd_x_social(args: argparse.Namespace, settings: Settings) -> int:
    from wow_sloptoon.x_publisher import build_x_campaign_payload, build_x_image_only_reply_payload
    from wow_sloptoon.x_social import (
        ACCENT_PALETTE,
        build_x_social_kit,
        render_reply_meme_png,
        resolve_base_art,
    )

    action = args.x_social_action
    if action == "build":
        res = build_x_social_kit(settings.project_root)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        rm = res["reply_memes"]
        camps = res["campaigns"]
        print(
            f"[OK] Built X social kit: {rm['count']} zero-watermark reply memes "
            f"(sheet: {rm['contact_sheet']}) + {len(camps)} campaigns"
        )
        for cid, c in camps.items():
            print(f"  - {cid} ({c['kind']}, {len(c['image_paths'])} img): {c['title']}")
        return 0

    if action == "reply-meme":
        art, default_accent = resolve_base_art(
            settings.project_root,
            base_id=args.base,
            image_path=args.image,
        )
        accent = ACCENT_PALETTE.get((args.accent or "").strip().lower(), default_accent)
        slug = "".join(ch if ch.isalnum() else "_" for ch in args.caption.lower()).strip("_")[:36] or "custom"
        out_path = (
            Path(args.out).expanduser().resolve()
            if args.out
            else (settings.project_root / "data" / "x_kit" / "reply_memes" / "custom" / f"{slug}.png")
        )
        rendered = render_reply_meme_png(
            art,
            args.caption,
            out_path,
            accent_rgb=accent,
            locale_code=args.locale,
        )
        payload = build_x_image_only_reply_payload(
            rendered,
            reply_to=args.reply_to or "",
            label=f"reply_{slug}",
        )
        if args.json:
            print(json.dumps(payload.to_dict(), ensure_ascii=False, indent=2))
        else:
            print(f"[REPLY MEME READY] text='' (0 chars, 0 watermark) -> {rendered}")
        return 0

    if action == "campaign":
        camp_json = settings.project_root / "data" / "x_kit" / "campaigns" / "campaigns.json"
        if not camp_json.exists():
            build_x_social_kit(settings.project_root)
        data = json.loads(camp_json.read_text(encoding="utf-8"))
        camps = data.get("campaigns", {})
        if args.campaign_id not in camps:
            avail = ", ".join(sorted(camps.keys()))
            print(f"[ERROR] Unknown campaign '{args.campaign_id}'. Available: {avail}", file=sys.stderr)
            return 1
        c = camps[args.campaign_id]
        payload = build_x_campaign_payload(
            c["campaign_id"],
            c["title"],
            c["text"],
            [Path(p) for p in c["image_paths"]],
            reply_text=c.get("reply_text", ""),
            kind=c.get("kind", "campaign"),
        )
        if args.json:
            print(json.dumps(payload.to_dict(), ensure_ascii=False, indent=2))
        else:
            print(f"[CAMPAIGN READY] {payload.episode_id} ({payload.kind}, {payload.weighted_chars}/280 chars)")
            print(payload.text)
            if payload.reply_text:
                print(f"\n[SELF-REPLY] {payload.reply_text}")
            for p in payload.image_paths:
                print(f"  img: {p}")
        return 0

    return 1


def cmd_build_site(args: argparse.Namespace, settings: Settings) -> int:
    built = _run_build_site(settings)
    print(f"Built static web archive: {built}")
    return 0


def cmd_build_stickers(args: argparse.Namespace, settings: Settings) -> int:
    from wow_sloptoon.reaction_pack import STICKER_LOCALE_ORDER, build_reaction_packs

    locales = tuple(args.locales) if getattr(args, "locales", None) else STICKER_LOCALE_ORDER
    result = build_reaction_packs(
        settings.project_root,
        site_dir=(None if args.local_only else settings.site_dir),
        locales=locales,
        persist_local_pack=True,
        force=bool(getattr(args, "force", False)),
    )
    manifest = result["manifest"]
    print(
        f"Built reaction sticker pack: {manifest['sticker_count']} stickers × "
        f"{len(manifest['locales'])} locales + clean (data/reaction_pack/)"
    )
    if manifest["skipped_ids"]:
        print(f"  Skipped missing sources: {', '.join(manifest['skipped_ids'])}", file=sys.stderr)
    return 0


def cmd_watermark(args: argparse.Namespace, settings: Settings) -> int:
    from wow_sloptoon import composer

    records = load_episode_records(settings.episodes_json)
    if not records:
        print(f"No episodes found in {settings.episodes_json}.")
        return 0

    if args.episode_id:
        target = _find_episode_record(records, args.episode_id)
        if target is None:
            print(f"[ERROR] Episode '{args.episode_id}' not found in {settings.episodes_json}.", file=sys.stderr)
            return 1
        targets = [target]
    else:
        targets = records

    site_url = (args.site_url or settings.archive_base_url or composer.DEFAULT_WATERMARK_URL).strip()
    watermarked_count = 0

    for record in targets:
        full_img = _resolve_episode_asset(record.full_image_rel, settings)
        if not full_img.exists():
            print(f"[SKIP] {record.episode_id}: missing {full_img}", file=sys.stderr)
            continue

        stamped = composer.retrofit_episode_watermark(
            full_img.parent,
            site_url=site_url,
            filename=full_img.name,
        )
        watermarked_count += 1
        print(f"[OK] Watermarked {record.episode_id}: {stamped}")

    print(
        f"Done! Watermarked {watermarked_count}/{len(targets)} episode(s) "
        f"(banner URL: {site_url})."
    )
    return 0


def cmd_autopilot(args: argparse.Namespace, settings: Settings) -> int:
    existing_records = load_episode_records(settings.episodes_json)
    existing_post_nos = {r.source_post_no for r in existing_records}

    print(f"[autopilot 1/4] Scouting unproduced recommend posts from '{settings.gallery_id}'...")
    scout = GalleryScout(gallery_id=settings.gallery_id)
    candidates = scout.scout_candidates(
        existing_post_nos=existing_post_nos,
        pages=args.pages,
        limit=5,
        fetch_bodies_for_top=5,
    )

    if args.dry_run:
        if candidates:
            post, score = candidates[0]
            if not post.body:
                post = scout.fetch_post_detail(post.post_no, base_post=post)
            print(f"[autopilot DRY-RUN] Top candidate #{post.post_no} (score={score:.2f}): {post.title}")
            _generate_for_post(
                post,
                settings=settings,
                dry_run=True,
                text_model=args.text_model,
                image_model=args.image_model,
                max_workers=args.max_workers,
                skip_site=True,
            )
        else:
            print("[autopilot DRY-RUN] No new unproduced recommend candidates found.")
        print(
            f"[autopilot DRY-RUN] Would run: generate (only if GEMINI_API_KEY and {PAID_API_OPT_IN_ENV}=1 set) -> build-site"
            + (" -> deploy-pages.ps1" if args.deploy else "")
            + "."
        )
        return 0

    if candidates and _has_real_gemini_api_key(settings) and is_paid_api_opted_in():
        post, score = candidates[0]
        if not post.body:
            post = scout.fetch_post_detail(post.post_no, base_post=post)
        print(f"[autopilot 2/4] Generating episode from #{post.post_no} (score={score:.2f}): {post.title}")
        _generate_for_post(
            post,
            settings=settings,
            dry_run=False,
            text_model=args.text_model,
            image_model=args.image_model,
            max_workers=args.max_workers,
            skip_site=True,
        )
    elif not candidates:
        print("[autopilot 2/4] No new unproduced recommend posts found; refreshing static archive.")
    elif not _has_real_gemini_api_key(settings):
        print("[autopilot 2/4] GEMINI_API_KEY not set; skipping episode generation.")
    else:
        print(
            f"[autopilot 2/4] Paid API hard lock active ({PAID_API_OPT_IN_ENV}=1 not set); "
            "skipping paid episode generation and proceeding to static archive build."
        )

    print("[autopilot 3/4] Building static web archive (site/)...")
    built = _run_build_site(settings)
    print(f"  Archive built: {built}")

    if args.deploy:
        rc = _run_deploy_pages_script(settings)
        if rc != 0:
            print(f"[autopilot ERROR] deploy-pages.ps1 exited with code {rc}", file=sys.stderr)
            return rc
    else:
        print("[autopilot 4/4] Local run complete (pass --deploy to push to slopwow.github.io).")

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sloptoon",
        description="WOW Forever Sloptoon — Automated 2~2.5-head SD 4~7 cut gag webtoon pipeline for slopwow.github.io.",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=None,
        help="Override wow-forever-sloptoon project root directory.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # scout-global
    p_gscout = subparsers.add_parser(
        "scout-global",
        help="Scout and score cross-cultural WoW stories across EN/DE/FR/ES/ZH/KR public communities.",
    )
    p_gscout.add_argument(
        "--cultures",
        type=str,
        default=None,
        help="Comma-separated culture codes to scan (e.g. en,de,fr,es,zh,ko).",
    )
    p_gscout.add_argument(
        "--sources",
        type=str,
        default=None,
        help="Optional comma-separated source IDs (e.g. blizz_eu_de,ptt_wow_zh).",
    )
    p_gscout.add_argument("--limit", type=int, default=15, help="Maximum ranked candidates to return.")
    p_gscout.add_argument("--no-body", action="store_true", help="Rank from list metadata without fetching topic bodies.")
    p_gscout.add_argument("--include-skipped", action="store_true", help="Include SKIP-verdict posts in output.")
    p_gscout.add_argument("--from-json", type=Path, default=None, help="Evaluate an offline JSON export or Reddit listing file.")
    p_gscout.add_argument("--json", action="store_true", help="Output structured JSON report.")
    p_gscout.set_defaults(func=cmd_scout_global)

    # prep-cuts (6-language global brief / KR clean-cut preparation)
    p_prep = subparsers.add_parser(
        "prep-cuts",
        help="Audit a 6-language bundle.json and prepare Dual-Master 3-Ref image briefs or KR clean cuts.",
    )
    p_prep.add_argument("bundle", type=Path, help="Path to GlobalEpisodeBundle JSON file.")
    p_prep.add_argument("--anchor", type=Path, default=None, help="Approved Stage 1 cut_01 image path (triggers Stage 2 briefs).")
    p_prep.add_argument("--from-kr", type=str, default=None, help="Extract lossless clean cuts from an existing KR `/` episode (e.g. ep118).")
    p_prep.add_argument("--out-dir", type=Path, default=None, help="Optional output directory for briefs or extracted clean cuts.")
    p_prep.add_argument("--json", action="store_true", help="Output structured JSON manifest.")
    p_prep.set_defaults(func=cmd_prep_cuts)

    # publish-global (atomic 6-language compose + X kit + build-site)
    p_pub = subparsers.add_parser(
        "publish-global",
        help="Atomically compose all 6 global locales at identical #N, refresh @slopwowtoon X kit, and rebuild site/.",
    )
    p_pub.add_argument("bundle", type=Path, help="Path to GlobalEpisodeBundle JSON file.")
    p_pub.add_argument("--raw-dir", type=Path, required=True, help="Directory containing cut_01..cut_N artwork files.")
    p_pub.add_argument("--episode-number", type=int, default=None, help="Optional explicit episode number (defaults to next contiguous #N).")
    p_pub.add_argument("--overwrite", action="store_true", help="Allow overwriting an already-published story_key.")
    p_pub.add_argument("--skip-x-kit", action="store_true", help="Skip refreshing data/x_kit/.")
    p_pub.add_argument("--skip-site", action="store_true", help="Skip rebuilding site/.")
    p_pub.add_argument("--post-x", action="store_true", help="Also auto-publish the new episode to @slopwowtoon on X.")
    p_pub.add_argument("--x-backend", choices=["auto", "api", "cdp"], default="auto", help="Backend used with --post-x.")
    p_pub.add_argument("--json", action="store_true", help="Output structured JSON result.")
    p_pub.set_defaults(func=cmd_publish_global)

    # publish-x (idempotent @slopwowtoon X upload & ledger)
    p_px = subparsers.add_parser(
        "publish-x",
        help="Upload pending episodes to @slopwowtoon on X or inspect/record the idempotent posting ledger.",
    )
    p_px.add_argument("--backend", choices=["auto", "api", "cdp"], default="auto", help="Posting backend (default: auto).")
    p_px.add_argument("--episode", type=str, default=None, help="Optional comma-separated episode IDs (e.g. en013,en014).")
    p_px.add_argument("--limit", type=int, default=None, help="Maximum pending episodes to publish in this run.")
    p_px.add_argument("--delay", type=float, default=15.0, help="Seconds between consecutive posts (default: 15).")
    p_px.add_argument("--cdp-url", type=str, default=None, help="Chrome CDP HTTP URL (default: http://127.0.0.1:9222).")
    p_px.add_argument("--dry-run", action="store_true", help="Preview pending posts without uploading.")
    p_px.add_argument("--queue-json", action="store_true", help="Emit pending post payloads + 4-image paths as JSON.")
    p_px.add_argument("--promo-image", type=Path, default=None, help="Path to a ready 1-cut promo image (built-in image-generator) to post on X.")
    p_px.add_argument("--promo-cut", type=Path, default=None, help="Path to a selected comic cut image to wrap into a 1080x1260 1-image X promo meme card.")
    p_px.add_argument("--caption", type=str, default=None, help="Punchy meme caption (baked onto card with --promo-cut, or used as tweet lead with --promo-image).")
    p_px.add_argument("--tweet-text", type=str, default=None, help="Optional custom X post lead text (with --promo-image or --promo-cut).")
    p_px.add_argument("--render-only", action="store_true", help="Prepare the promo image/payload JSON without posting.")
    p_px.add_argument("--record", nargs=2, metavar=("EPISODE_ID", "TWEET_URL"), default=None, help="Record a published tweet URL into published_x.json.")
    p_px.add_argument("--kind", type=str, default="promo_meme", help="Post kind stored with --record / --promo-image (default: promo_meme).")
    p_px.add_argument("--method", type=str, default="chrome-devtools", help="Method label stored with --record.")
    p_px.add_argument("--json", action="store_true", help="Output structured JSON.")
    p_px.set_defaults(func=cmd_publish_x)

    # x-social (Pillar 1 sticker drop, Pillar 5 fandom cards, Pillar 6 zero-text reply memes)
    p_xs = subparsers.add_parser(
        "x-social",
        help="Build zero-watermark X reply memes (0 text), Discord sticker drops, and fandom engagement cards.",
    )
    xs_sub = p_xs.add_subparsers(dest="x_social_action", required=True)

    p_xs_build = xs_sub.add_parser("build", help="Render all 28 reply memes, contact sheet, sticker drops, and fandom cards.")
    p_xs_build.add_argument("--json", action="store_true", help="Output structured JSON.")
    p_xs_build.set_defaults(func=cmd_x_social)

    p_xs_rm = xs_sub.add_parser("reply-meme", help="Render 1 custom zero-watermark reply meme with strictly empty tweet text.")
    p_xs_rm.add_argument("--base", type=str, default=None, help="Sticker/reply/turnaround ID (e.g. who_pulled, oom, hunter_bear).")
    p_xs_rm.add_argument("--image", type=Path, default=None, help="Optional raw image path instead of --base.")
    p_xs_rm.add_argument("--caption", type=str, required=True, help="Bold caption baked inside the image (supports \\n for 2 lines).")
    p_xs_rm.add_argument("--accent", type=str, default=None, help="Accent color name (red/blue/purple/green/gold/orange/pink/dark).")
    p_xs_rm.add_argument("--locale", type=str, default="en", help="Caption font locale (default: en).")
    p_xs_rm.add_argument("--reply-to", type=str, default=None, help="Optional target X status URL/ID.")
    p_xs_rm.add_argument("--out", type=Path, default=None, help="Optional output PNG path.")
    p_xs_rm.add_argument("--json", action="store_true", help="Output image-only XPostPayload JSON.")
    p_xs_rm.set_defaults(func=cmd_x_social)

    p_xs_camp = xs_sub.add_parser("campaign", help="Inspect a ready-to-post sticker drop or fandom campaign payload.")
    p_xs_camp.add_argument("campaign_id", type=str, help="Campaign ID (e.g. sticker_drop_01, fandom_pet_battle, fandom_cast_grid).")
    p_xs_camp.add_argument("--json", action="store_true", help="Output XPostPayload JSON.")
    p_xs_camp.set_defaults(func=cmd_x_social)

    # scout
    p_scout = subparsers.add_parser(
        "scout",
        help="Fetch and rank unproduced recommend posts from DCInside wowforever gallery.",
    )
    p_scout.add_argument("--pages", type=int, default=1, help="Number of recommend list pages to scan.")
    p_scout.add_argument("--limit", type=int, default=10, help="Maximum ranked candidates to display.")
    p_scout.add_argument("--no-body", action="store_true", help="Rank from list metadata only without fetching post bodies.")
    p_scout.add_argument("--json", action="store_true", help="Output candidates as JSON.")
    p_scout.set_defaults(func=cmd_scout)

    # generate
    p_gen = subparsers.add_parser(
        "generate",
        help="Generate a 4~7 cut SD sloptoon episode from a post, top scout candidate, or existing script.json.",
    )
    target_group = p_gen.add_mutually_exclusive_group(required=True)
    target_group.add_argument("--post-no", type=str, help="Specific DCInside wowforever post number.")
    target_group.add_argument("--auto", action="store_true", help="Automatically select the top unproduced recommend post.")
    target_group.add_argument("--from-script", type=Path, help="Render and compose from an existing script.json file.")
    p_gen.add_argument("--dry-run", action="store_true", help="Build/validate preview script without calling Gemini API or modifying data/episodes.json.")
    p_gen.add_argument(
        "--locale",
        type=str,
        default=None,
        choices=["en", "de", "fr", "es", "zh", "ko", "ko_reddit"],
        help="Audit `--from-script` against a global edition locale via `audit_global_script`.",
    )
    p_gen.add_argument("--text-model", type=str, default=None, help=f"Override Gemini text model (default: {DEFAULT_TEXT_MODEL}).")
    p_gen.add_argument(
        "--model",
        "--image-model",
        dest="image_model",
        type=str,
        default=None,
        choices=list(SUPPORTED_IMAGE_MODELS),
        help="Select Gemini image model.",
    )
    p_gen.add_argument("--max-workers", type=int, default=3, help="Concurrent image-generation workers (default: 3).")
    p_gen.add_argument("--episode-number", type=int, default=None, help="Override sequential episode number.")
    p_gen.add_argument("--pages", type=int, default=1, help="Pages to scan when using --auto.")
    p_gen.add_argument("--skip-site", action="store_true", help="Skip rebuilding static site after generation.")
    p_gen.set_defaults(func=cmd_generate)

    # compose
    p_comp = subparsers.add_parser(
        "compose",
        help="Re-compose an existing episode from script.json + raw_cuts without regenerating images.",
    )
    p_comp.add_argument("episode_id", type=str, help="Episode ID (e.g. ep001 or 1).")
    p_comp.add_argument("--script", type=Path, default=None, help="Optional path to script.json.")
    p_comp.add_argument("--raw-dir", type=Path, default=None, help="Optional path to raw_cuts directory.")
    p_comp.add_argument("--output-dir", type=Path, default=None, help="Optional output episode directory.")
    p_comp.add_argument("--no-watermark", action="store_true", help="Skip bottom archive CTA watermark banner.")
    p_comp.add_argument("--skip-site", action="store_true", help="Skip rebuilding static site after compose.")
    p_comp.set_defaults(func=cmd_compose)

    # build-site
    p_site = subparsers.add_parser(
        "build-site",
        help="Build the static #FFFFFF webtoon archive into site/.",
    )
    p_site.set_defaults(func=cmd_build_site)

    # build-stickers
    p_stickers = subparsers.add_parser(
        "build-stickers",
        help="Generate 6-language + clean DCCon-style 512x512 reaction sticker packs & ZIP bundles.",
    )
    p_stickers.add_argument(
        "--locales",
        nargs="+",
        choices=["en", "de", "fr", "es", "zh", "ko"],
        default=None,
        help="Optional subset of locales to render (default: all 6).",
    )
    p_stickers.add_argument(
        "--local-only",
        action="store_true",
        help="Write only to data/reaction_pack/ without syncing into site/.",
    )
    p_stickers.add_argument(
        "--force",
        action="store_true",
        help="Force re-rendering all stickers even when cached PNGs match the current spec.",
    )
    p_stickers.set_defaults(func=cmd_build_stickers)

    # watermark (alias: watermark-all)
    p_wm = subparsers.add_parser(
        "watermark",
        aliases=["watermark-all"],
        help="Idempotently apply the Sloptoon bottom watermark CTA banner to episodes in data/episodes.json.",
    )
    p_wm.add_argument(
        "--site-url",
        type=str,
        default="slopwow.github.io",
        help="Archive domain shown in the bottom watermark banner (default: slopwow.github.io).",
    )
    p_wm.add_argument(
        "--episode-id",
        type=str,
        default=None,
        help="Optional single episode ID to watermark (default: all episodes).",
    )
    p_wm.set_defaults(func=cmd_watermark)

    # autopilot
    p_auto = subparsers.add_parser(
        "autopilot",
        help="End-to-end static archive pipeline: scout -> generate -> build-site -> optional deploy.",
    )
    p_auto.add_argument("--deploy", action="store_true", help="Run deploy-pages.ps1 to publish site/ to slopwow.github.io.")
    p_auto.add_argument("--dry-run", action="store_true", help="Preview scout + dry-run script without API calls or deploy.")
    p_auto.add_argument("--text-model", type=str, default=None, help=f"Override Gemini text model (default: {DEFAULT_TEXT_MODEL}).")
    p_auto.add_argument(
        "--model",
        "--image-model",
        dest="image_model",
        type=str,
        default=None,
        choices=list(SUPPORTED_IMAGE_MODELS),
        help="Select Gemini image model.",
    )
    p_auto.add_argument("--max-workers", type=int, default=3, help="Concurrent image-generation workers (default: 3).")
    p_auto.add_argument("--pages", type=int, default=1, help="Recommend list pages to scan.")
    p_auto.set_defaults(func=cmd_autopilot)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _configure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = load_settings(project_root=args.project_root)

    try:
        return int(args.func(args, settings))
    except GalleryAccessBlockedError as exc:
        print(f"[BLOCKED] {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
