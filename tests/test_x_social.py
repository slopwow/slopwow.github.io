"""Unit & integration tests for SlopWowToon X social growth kit (Pillars 1, 5, and 6)."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from wow_sloptoon import cli
from wow_sloptoon.x_publisher import (
    build_x_campaign_payload,
    build_x_image_only_reply_payload,
    extract_x_tweet_id,
    x_weighted_length,
)
from wow_sloptoon.x_social import (
    EXTRA_REPLY_MEMES,
    REPLY_MEME_SIZE,
    render_caption_this_card,
    render_cast_crime_grid_card,
    render_pet_battle_card,
    render_reply_meme_png,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_reply_meme_is_zero_watermark_and_image_only_payload(tmp_path: Path) -> None:
    """Pillar 6: reply memes must have ZERO watermark and strictly empty tweet text."""
    sample = Image.new("RGB", (500, 460), (255, 255, 255))
    # Narrow central figure so the bottom-right inner corner stays pure white unless a watermark leaks
    for y in range(60, 400):
        for x in range(190, 310):
            sample.putpixel((x, y), (140, 90, 230))

    out_png = render_reply_meme_png(
        sample,
        "BLAME THE\nHUNTER",
        tmp_path / "blame_hunter.png",
        accent_rgb=(21, 128, 61),
    )
    assert out_png.exists()
    with Image.open(out_png) as im:
        assert im.size == (REPLY_MEME_SIZE, REPLY_MEME_SIZE)
        # Bottom-right inner corner must remain pure white (zero watermark!)
        corner = im.convert("RGB").crop((590, 705, 735, 740))
        extrema = corner.getextrema()
        assert all(lo >= 250 for lo, _ in extrema), f"Watermark leaked in bottom-right: {extrema}"

    payload = build_x_image_only_reply_payload(
        out_png,
        reply_to="https://x.com/Warcraft/status/1999999999999999999",
    )
    assert payload.text == ""
    assert payload.weighted_chars == 0
    assert payload.kind == "reply_meme"
    assert payload.reply_to_tweet_id == "1999999999999999999"
    assert extract_x_tweet_id("123456789") == "123456789"
    d = payload.to_dict()
    assert d["text"] == ""
    assert d["weighted_chars"] == 0
    assert d["reply_to_tweet_id"] == "1999999999999999999"


def test_extra_reply_memes_unique_and_non_empty() -> None:
    ids = [m.id for m in EXTRA_REPLY_MEMES]
    assert len(set(ids)) == len(EXTRA_REPLY_MEMES)
    for m in EXTRA_REPLY_MEMES:
        assert m.caption.strip()
        assert m.sources


def test_fandom_cards_render_clean_dimensions(tmp_path: Path) -> None:
    """Pillar 5: Pet Battle, Caption This, and 9-Cast Crime Grid render cleanly at $0."""
    pet_img = render_pet_battle_card(PROJECT_ROOT, tmp_path / "pet_battle.png")
    assert pet_img.exists()
    with Image.open(pet_img) as im:
        assert im.size == (1200, 900)

    sample = Image.new("RGB", (600, 500), (255, 255, 255))
    for y in range(100, 480):
        for x in range(140, 460):
            sample.putpixel((x, y), (90, 120, 220))
    cap_img = render_caption_this_card(sample, tmp_path / "caption_this.png")
    assert cap_img.exists()
    with Image.open(cap_img) as im:
        assert im.size == (1080, 1080)

    grid_img = render_cast_crime_grid_card(PROJECT_ROOT, tmp_path / "cast_grid.png")
    assert grid_img.exists()
    with Image.open(grid_img) as im:
        assert im.size == (1080, 1260)


def test_campaign_payload_link_in_reply_and_cli_reply_meme(tmp_path: Path, capsys) -> None:
    """Pillar 1/5 campaign payloads enforce Link-in-Reply limits, and CLI emits text='' JSON."""
    img1 = tmp_path / "a.png"
    Image.new("RGB", (128, 128), (255, 255, 255)).save(img1)

    camp = build_x_campaign_payload(
        "sticker_drop_test",
        "Sticker Drop",
        "Free WoW Classic chibi stickers for your guild Discord (zero watermarks).",
        [img1],
        reply_text="Full pack: https://slopwow.github.io/en/stickers.html",
        kind="sticker_drop",
    )
    assert "http" not in camp.text
    assert "#" not in camp.text
    assert "slopwow.github.io/en/stickers.html" in camp.reply_text
    assert camp.weighted_chars <= 280
    assert x_weighted_length(camp.reply_text) <= 280

    out_custom = tmp_path / "custom_reply.png"
    rc = cli.main(
        [
            "x-social",
            "reply-meme",
            "--base",
            "who_pulled",
            "--caption",
            "AVERAGE\nPUG RUN",
            "--accent",
            "purple",
            "--out",
            str(out_custom),
            "--json",
        ]
    )
    assert rc == 0
    assert out_custom.exists()
    payload = json.loads(capsys.readouterr().out)
    assert payload["text"] == ""
    assert payload["weighted_chars"] == 0
    assert payload["kind"] == "reply_meme"
    assert len(payload["image_paths"]) == 1
