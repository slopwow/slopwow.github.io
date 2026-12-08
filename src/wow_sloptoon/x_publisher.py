"""Idempotent X (`@slopwowtoon`) episode publisher & persistent posting ledger.

Supports three clean, policy-compliant publishing paths:
1. Official X API (`--backend api` using OAuth 1.0a env credentials `X_API_KEY`,
   `X_API_SECRET`, `X_ACCESS_TOKEN`, `X_ACCESS_TOKEN_SECRET` — works headlessly in CI).
2. Local Chrome CDP (`--backend cdp` connecting to an already-authenticated Chrome
   remote-debugging endpoint at `SLOPTOON_X_CDP_URL`, default `http://127.0.0.1:9222`,
   0 paid API cost; immediately aborts on login wall or anti-bot challenge).
3. Agent `chrome-devtools` MCP workflow (`--queue-json` to fetch pending payloads and
   `--record <ep_id> <tweet_url>` to commit each verified live tweet to the ledger).

All paths share a single atomic ledger at `data/x_kit/published_x.json` so re-runs
never double-post an episode.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Sequence
from urllib.parse import quote

import httpx

from wow_sloptoon.config import DEFAULT_ARCHIVE_BASE_URL
from wow_sloptoon.en_edition import EnEpisodeRecord, load_en_episodes

X_MAX_WEIGHTED_CHARS = 280
X_TCO_URL_WEIGHT = 23
DEFAULT_X_HASHTAGS = "#WorldOfWarcraft #WoWClassic #Webcomic"
_URL_RE = re.compile(r"https?://\S+")
_CHALLENGE_RE = re.compile(
    r"(?:verify\s+your\s+identity|are\s+you\s+human|arkose|captcha|unusual\s+login|account\s+locked|suspicious\s+activity)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class XPostPayload:
    episode_id: str
    episode_number: int
    title: str
    text: str
    weighted_chars: int
    episode_url: str
    image_paths: tuple[Path, ...]
    kind: str = "grid"
    meme_caption: str = ""
    reply_text: str = ""
    reply_to_tweet_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "episode_id": self.episode_id,
            "episode_number": self.episode_number,
            "title": self.title,
            "kind": self.kind,
            "meme_caption": self.meme_caption,
            "text": self.text,
            "weighted_chars": self.weighted_chars,
            "episode_url": self.episode_url,
            "image_paths": [str(p) for p in self.image_paths],
        }
        if self.reply_text:
            data["reply_text"] = self.reply_text
            data["reply_weighted_chars"] = x_weighted_length(self.reply_text)
        if self.reply_to_tweet_id:
            data["reply_to_tweet_id"] = self.reply_to_tweet_id
        return data


def extract_x_tweet_id(tweet_url_or_id: str) -> str:
    """Extract a numeric X status ID from a full URL or raw ID string."""
    raw = (tweet_url_or_id or "").strip()
    if not raw:
        return ""
    if raw.isdigit():
        return raw
    m = re.search(r"/status/(\d+)", raw)
    return m.group(1) if m else ""


def build_x_image_only_reply_payload(
    image_path: Path,
    *,
    reply_to: str = "",
    label: str = "reply_meme",
) -> XPostPayload:
    """Build a strictly ZERO-text image-only X reply payload (Pillar 6 viral meme reply).

    Enforces `text == ""` and `weighted_chars == 0` so zero promo/commentary leaks outside the image.
    """
    img = Path(image_path).resolve()
    if not img.exists():
        raise FileNotFoundError(f"Reply meme image not found: {img}")
    return XPostPayload(
        episode_id=label.strip() or "reply_meme",
        episode_number=0,
        title=img.stem,
        text="",
        weighted_chars=0,
        episode_url="",
        image_paths=(img,),
        kind="reply_meme",
        meme_caption="",
        reply_text="",
        reply_to_tweet_id=extract_x_tweet_id(reply_to),
    )


def build_x_campaign_payload(
    campaign_id: str,
    title: str,
    text: str,
    image_paths: Sequence[Path],
    *,
    reply_text: str = "",
    kind: str = "campaign",
    episode_url: str = "",
) -> XPostPayload:
    """Build a non-episode X campaign payload (Sticker Drop / Fandom) with optional Link-in-Reply."""
    resolved = tuple(Path(p).resolve() for p in image_paths[:4])
    for p in resolved:
        if not p.exists():
            raise FileNotFoundError(f"Campaign image not found: {p}")
    clean_text = (text or "").strip()
    clean_reply = (reply_text or "").strip()
    if x_weighted_length(clean_text) > X_MAX_WEIGHTED_CHARS:
        raise ValueError(f"Campaign main text exceeds {X_MAX_WEIGHTED_CHARS} X weighted chars.")
    if clean_reply and x_weighted_length(clean_reply) > X_MAX_WEIGHTED_CHARS:
        raise ValueError(f"Campaign reply text exceeds {X_MAX_WEIGHTED_CHARS} X weighted chars.")
    return XPostPayload(
        episode_id=campaign_id.strip(),
        episode_number=0,
        title=title.strip(),
        text=clean_text,
        weighted_chars=x_weighted_length(clean_text),
        episode_url=episode_url.strip(),
        image_paths=resolved,
        kind=kind.strip() or "campaign",
        reply_text=clean_reply,
    )


def _x_char_weight(ch: str) -> int:
    """Official X weighted char length: Latin/punctuation=1, emoji/CJK/wide=2."""
    cp = ord(ch)
    if (
        cp <= 0x10FF
        or 0x2000 <= cp <= 0x200D
        or 0x2010 <= cp <= 0x201F
        or 0x2032 <= cp <= 0x2037
    ):
        return 1
    return 2


def x_weighted_length(text: str) -> int:
    """Compute X weighted character length (URLs=23 via t.co, emojis/CJK=2)."""
    total = 0
    pos = 0
    for m in _URL_RE.finditer(text):
        total += sum(_x_char_weight(ch) for ch in text[pos : m.start()])
        total += X_TCO_URL_WEIGHT
        pos = m.end()
    total += sum(_x_char_weight(ch) for ch in text[pos:])
    return total


def format_x_post_text(
    ep: EnEpisodeRecord,
    *,
    base_url: str = DEFAULT_ARCHIVE_BASE_URL,
    hashtags: str = DEFAULT_X_HASHTAGS,
) -> str:
    """Format a crisp <=280 weighted-char X post matching `@slopwowtoon`'s house style."""
    clean_base = (base_url or DEFAULT_ARCHIVE_BASE_URL).strip().rstrip("/")
    ep_url = f"{clean_base}/en/episodes/{ep.episode_id}.html"
    header = f"EP.{ep.episode_number:02d} - {ep.title.strip()}"
    tail = f"\n\n{ep_url}\n{hashtags.strip()}" if hashtags.strip() else f"\n\n{ep_url}"
    hook = (ep.x_hook or ep.subtitle or "").strip()

    def _assemble(body: str) -> str:
        return f"{header}\n\n{body}{tail}" if body else f"{header}{tail}"

    candidate = _assemble(hook)
    if x_weighted_length(candidate) <= X_MAX_WEIGHTED_CHARS:
        return candidate

    budget = X_MAX_WEIGHTED_CHARS - x_weighted_length(_assemble(""))
    if budget <= 10:
        # Extreme title fallback: drop extra hashtags if needed
        short_tail = f"\n\n{ep_url}"
        trimmed_header = header[: max(20, X_MAX_WEIGHTED_CHARS - X_TCO_URL_WEIGHT - 4)].rstrip()
        return f"{trimmed_header}{short_tail}"

    # Trim hook cleanly at word boundary to fit budget with trailing ellipsis
    words = hook.split()
    kept: list[str] = []
    for word in words:
        probe = (" ".join(kept + [word]) + "…").strip()
        if x_weighted_length(_assemble(probe)) <= X_MAX_WEIGHTED_CHARS:
            kept.append(word)
        else:
            break
    if kept:
        return _assemble(" ".join(kept).rstrip(".,;:- ") + "…")
    return _assemble(hook[: max(1, budget - 3)].rstrip() + "…")


def format_x_promo_text(
    ep: EnEpisodeRecord,
    *,
    meme_caption: str = "",
    custom_text: str = "",
    base_url: str = DEFAULT_ARCHIVE_BASE_URL,
    hashtags: str = DEFAULT_X_HASHTAGS,
) -> str:
    """Format a punchy <=280 weighted-char X post accompanying a 1-image promo meme card."""
    clean_base = (base_url or DEFAULT_ARCHIVE_BASE_URL).strip().rstrip("/")
    ep_url = f"{clean_base}/en/episodes/{ep.episode_id}.html"
    tag_block = f"\n{hashtags.strip()}" if hashtags.strip() else ""
    tail = f"\n\nRead the full comic free (6 languages):\n{ep_url}{tag_block}"
    lead = (custom_text or "").strip() or (meme_caption or "").strip() or f"EP.{ep.episode_number:02d} — {ep.title.strip()}"

    candidate = f"{lead}{tail}"
    if x_weighted_length(candidate) <= X_MAX_WEIGHTED_CHARS:
        return candidate

    short_tail = f"\n\nFull comic (6 langs): {ep_url}{tag_block}"
    if x_weighted_length(f"{lead}{short_tail}") <= X_MAX_WEIGHTED_CHARS:
        return f"{lead}{short_tail}"

    budget = X_MAX_WEIGHTED_CHARS - x_weighted_length(short_tail) - 2
    words = lead.split()
    kept: list[str] = []
    for word in words:
        probe = " ".join(kept + [word]) + "…"
        if x_weighted_length(probe) <= max(10, budget):
            kept.append(word)
        else:
            break
    trimmed = (" ".join(kept).rstrip(".,;:- ") + "…") if kept else (lead[: max(10, budget)] + "…")
    return f"{trimmed}{short_tail}"


def build_x_promo_image_payload(
    ep: EnEpisodeRecord,
    *,
    image_path: Path,
    tweet_text: str = "",
    caption: str = "",
    kind: str = "promo_meme",
    base_url: str = DEFAULT_ARCHIVE_BASE_URL,
) -> XPostPayload:
    """Build a 1-image X promo payload directly from a curated promo visual (built-in image-generator)."""
    img = Path(image_path).resolve()
    if not img.exists():
        raise FileNotFoundError(f"Promo image not found: {img}")
    clean_base = (base_url or DEFAULT_ARCHIVE_BASE_URL).strip().rstrip("/")
    text = format_x_promo_text(
        ep,
        meme_caption=caption,
        custom_text=tweet_text,
        base_url=base_url,
    )
    return XPostPayload(
        episode_id=ep.episode_id,
        episode_number=ep.episode_number,
        title=ep.title,
        text=text,
        weighted_chars=x_weighted_length(text),
        episode_url=f"{clean_base}/en/episodes/{ep.episode_id}.html",
        image_paths=(img,),
        kind=kind,
        meme_caption=(caption or tweet_text).strip(),
    )


def build_x_promo_meme_payload(
    project_root: Path,
    ep: EnEpisodeRecord,
    *,
    cut_image_path: Path,
    caption: str,
    tweet_text: str = "",
    out_path: Path | None = None,
    base_url: str = DEFAULT_ARCHIVE_BASE_URL,
) -> XPostPayload:
    """Render a curated 1-image X promo meme card and return its ready-to-post payload."""
    from wow_sloptoon.x_branding import render_x_promo_meme_card

    root = Path(project_root)
    clean_base = (base_url or DEFAULT_ARCHIVE_BASE_URL).strip().rstrip("/")
    target = (
        Path(out_path)
        if out_path is not None
        else (root / "data" / "x_kit" / "promo" / f"{ep.episode_id}_meme.jpg")
    )
    rendered = render_x_promo_meme_card(
        Path(cut_image_path),
        caption,
        target,
        episode_number=ep.episode_number,
        cta_url=clean_base.replace("https://", "").replace("http://", ""),
    )
    text = format_x_promo_text(
        ep,
        meme_caption=caption,
        custom_text=tweet_text,
        base_url=base_url,
    )
    return XPostPayload(
        episode_id=ep.episode_id,
        episode_number=ep.episode_number,
        title=ep.title,
        text=text,
        weighted_chars=x_weighted_length(text),
        episode_url=f"{clean_base}/en/episodes/{ep.episode_id}.html",
        image_paths=(rendered.resolve(),),
        kind="promo_meme",
        meme_caption=caption.strip(),
    )


def ledger_path(project_root: Path) -> Path:
    return Path(project_root) / "data" / "x_kit" / "published_x.json"


def load_x_ledger(project_root: Path) -> dict[str, dict[str, Any]]:
    path = ledger_path(project_root)
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("posts"), dict):
        return dict(raw["posts"])
    if isinstance(raw, dict):
        return {k: v for k, v in raw.items() if isinstance(v, dict)}
    return {}


def save_x_ledger(project_root: Path, posts: dict[str, dict[str, Any]]) -> Path:
    path = ledger_path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = dict(
        sorted(
            posts.items(),
            key=lambda kv: (int(kv[1].get("episode_number", 0)), kv[0]),
        )
    )
    payload = {
        "handle": "@slopwowtoon",
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "posts": ordered,
    }
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def record_published_x_episode(
    project_root: Path,
    episode_id: str,
    tweet_url: str,
    *,
    episode_number: int | None = None,
    title: str = "",
    method: str = "chrome-devtools",
    kind: str = "promo_meme",
    published_at: str | None = None,
) -> dict[str, Any]:
    """Record a verified live X post URL in `data/x_kit/published_x.json`."""
    root = Path(project_root)
    posts = load_x_ledger(root)
    if episode_number is None or not title:
        en_json = root / "data" / "en" / "episodes.json"
        if en_json.exists():
            for rec in load_en_episodes(en_json):
                if rec.episode_id == episode_id:
                    episode_number = episode_number or rec.episode_number
                    title = title or rec.title
                    break
    entry = {
        "episode_number": int(episode_number or 0),
        "title": title,
        "tweet_url": tweet_url.strip(),
        "published_at": published_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "method": method,
        "kind": kind,
    }
    posts[episode_id] = entry
    save_x_ledger(root, posts)
    return entry


def resolve_x_pack_images(project_root: Path, ep: EnEpisodeRecord) -> tuple[Path, ...]:
    """Return up to 4 ordered swipe images for an English episode (`1_page_1.*` .. `4_follow_cta.png`)."""
    root = Path(project_root)
    pack_dir = root / "data" / "x_kit" / "posts" / ep.episode_id
    if pack_dir.exists():
        imgs = sorted(
            p for p in pack_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        )
        if imgs:
            return tuple(imgs[:4])

    fallback = [root / rel for rel in ep.page_images_rel[:4] if (root / rel).exists()]
    if not fallback and (root / ep.full_image_rel).exists():
        fallback = [root / ep.full_image_rel]
    return tuple(fallback)


def build_x_post_payload(
    project_root: Path,
    ep: EnEpisodeRecord,
    *,
    base_url: str = DEFAULT_ARCHIVE_BASE_URL,
) -> XPostPayload:
    text = format_x_post_text(ep, base_url=base_url)
    images = resolve_x_pack_images(project_root, ep)
    clean_base = (base_url or DEFAULT_ARCHIVE_BASE_URL).strip().rstrip("/")
    return XPostPayload(
        episode_id=ep.episode_id,
        episode_number=ep.episode_number,
        title=ep.title,
        text=text,
        weighted_chars=x_weighted_length(text),
        episode_url=f"{clean_base}/en/episodes/{ep.episode_id}.html",
        image_paths=images,
    )


def pending_x_episodes(
    project_root: Path,
    *,
    episode_ids: Sequence[str] | None = None,
    include_published: bool = False,
    base_url: str = DEFAULT_ARCHIVE_BASE_URL,
) -> list[XPostPayload]:
    """Return unposted English episodes in ascending episode_number order."""
    root = Path(project_root)
    en_json = root / "data" / "en" / "episodes.json"
    if not en_json.exists():
        return []
    records = load_en_episodes(en_json)
    published = set() if include_published else set(load_x_ledger(root).keys())
    wanted = {eid.strip() for eid in episode_ids} if episode_ids else None

    queue: list[XPostPayload] = []
    for rec in records:
        if wanted is not None and rec.episode_id not in wanted:
            continue
        if rec.episode_id in published:
            continue
        queue.append(build_x_post_payload(root, rec, base_url=base_url))
    return queue


# ---------------------------------------------------------------------------
# Backend 1: Official X API (OAuth 1.0a v1.1 media upload + v2 /2/tweets)
# ---------------------------------------------------------------------------

def _oauth1_header(
    method: str,
    url: str,
    *,
    consumer_key: str,
    consumer_secret: str,
    token: str,
    token_secret: str,
    extra_params: dict[str, str] | None = None,
) -> str:
    oauth_params = {
        "oauth_consumer_key": consumer_key,
        "oauth_nonce": secrets.token_hex(16),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": str(int(time.time())),
        "oauth_token": token,
        "oauth_version": "1.0",
    }
    sig_params = dict(oauth_params)
    if extra_params:
        sig_params.update(extra_params)
    param_str = "&".join(
        f"{quote(k, safe='')}={quote(str(v), safe='')}" for k, v in sorted(sig_params.items())
    )
    base_str = "&".join(
        [method.upper(), quote(url, safe=""), quote(param_str, safe="")]
    )
    signing_key = f"{quote(consumer_secret, safe='')}&{quote(token_secret, safe='')}"
    sig = base64.b64encode(
        hmac.new(signing_key.encode("utf-8"), base_str.encode("utf-8"), hashlib.sha1).digest()
    ).decode("ascii")
    oauth_params["oauth_signature"] = sig
    return "OAuth " + ", ".join(
        f'{quote(k, safe="")}="{quote(v, safe="")}"' for k, v in sorted(oauth_params.items())
    )


def has_x_api_credentials() -> bool:
    return all(
        bool((os.environ.get(k) or "").strip())
        for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")
    )


def post_via_x_api(payload: XPostPayload) -> str:
    """Upload up to 4 images and publish a tweet via official X API OAuth 1.0a."""
    ck = (os.environ.get("X_API_KEY") or "").strip()
    cs = (os.environ.get("X_API_SECRET") or "").strip()
    tk = (os.environ.get("X_ACCESS_TOKEN") or "").strip()
    ts = (os.environ.get("X_ACCESS_TOKEN_SECRET") or "").strip()
    if not (ck and cs and tk and ts):
        raise RuntimeError(
            "Missing X API credentials (X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET)."
        )

    media_ids: list[str] = []
    upload_url = "https://upload.twitter.com/1.1/media/upload.json"
    tweet_url_ep = "https://api.x.com/2/tweets"

    with httpx.Client(timeout=45.0) as client:
        for img_path in payload.image_paths[:4]:
            auth = _oauth1_header(
                "POST", upload_url, consumer_key=ck, consumer_secret=cs, token=tk, token_secret=ts
            )
            with img_path.open("rb") as fh:
                resp = client.post(
                    upload_url,
                    headers={"Authorization": auth},
                    files={"media": (img_path.name, fh, "application/octet-stream")},
                )
            resp.raise_for_status()
            media_ids.append(str(resp.json()["media_id_string"]))

        body: dict[str, Any] = {}
        if payload.text:
            body["text"] = payload.text
        if media_ids:
            body["media"] = {"media_ids": media_ids}
        if payload.reply_to_tweet_id:
            body["reply"] = {"in_reply_to_tweet_id": payload.reply_to_tweet_id}
        if not body:
            raise ValueError("Cannot publish an empty X post with neither text nor media.")
        auth_t = _oauth1_header(
            "POST", tweet_url_ep, consumer_key=ck, consumer_secret=cs, token=tk, token_secret=ts
        )
        t_resp = client.post(
            tweet_url_ep,
            headers={"Authorization": auth_t, "Content-Type": "application/json"},
            json=body,
        )
        t_resp.raise_for_status()
        tweet_id = str(t_resp.json()["data"]["id"])

        # Optional Link-in-Reply self-reply (keeps main post link-free for higher X reach)
        if payload.reply_text:
            reply_body = {
                "text": payload.reply_text,
                "reply": {"in_reply_to_tweet_id": tweet_id},
            }
            auth_r = _oauth1_header(
                "POST", tweet_url_ep, consumer_key=ck, consumer_secret=cs, token=tk, token_secret=ts
            )
            r_resp = client.post(
                tweet_url_ep,
                headers={"Authorization": auth_r, "Content-Type": "application/json"},
                json=reply_body,
            )
            r_resp.raise_for_status()

        return f"https://x.com/slopwowtoon/status/{tweet_id}"


# ---------------------------------------------------------------------------
# Backend 2: Zero-Cost Local Chrome CDP Automation (`websockets` + `httpx`)
# ---------------------------------------------------------------------------

async def _cdp_post_single(payload: XPostPayload, cdp_http_url: str) -> str:
    import websockets  # installed in project environment

    base = cdp_http_url.rstrip("/")
    async with httpx.AsyncClient(timeout=15.0) as client:
        tabs = (await client.get(f"{base}/json/list")).json()
    target = next(
        (t for t in tabs if t.get("type") == "page" and "x.com" in (t.get("url") or "")),
        None,
    )
    if target is None:
        target = next((t for t in tabs if t.get("type") == "page"), None)
    if target is None or not target.get("webSocketDebuggerUrl"):
        raise RuntimeError(
            f"No inspectable Chrome tab found at {base}. Start Chrome with --remote-debugging-port "
            "or use the chrome-devtools MCP workflow."
        )

    ws_url = target["webSocketDebuggerUrl"]
    msg_id = 0

    async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
        async def send(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
            nonlocal msg_id
            msg_id += 1
            cid = msg_id
            await ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
            while True:
                raw = json.loads(await ws.recv())
                if raw.get("id") == cid:
                    if "error" in raw:
                        raise RuntimeError(f"CDP {method} error: {raw['error']}")
                    return raw.get("result", {})

        async def eval_js(expr: str) -> Any:
            res = await send(
                "Runtime.evaluate",
                {"expression": expr, "awaitPromise": True, "returnByValue": True},
            )
            return res.get("result", {}).get("value")

        await send("Page.enable")
        await send("DOM.enable")
        await send("Runtime.enable")

        await send("Page.navigate", {"url": "https://x.com/compose/post"})
        for _ in range(20):
            await asyncio.sleep(0.5)
            state = await eval_js(
                """(() => {
                  const txt = document.body ? document.body.innerText : '';
                  const box = document.querySelector('[data-testid="tweetTextarea_0"]');
                  const login = location.pathname.includes('/login') || location.pathname.includes('/i/flow/login');
                  return { ready: Boolean(box), login, snippet: txt.slice(0, 600) };
                })()"""
            )
            if state and state.get("login"):
                raise RuntimeError("X session is not signed in. Please sign in first.")
            if state and _CHALLENGE_RE.search(state.get("snippet") or ""):
                raise RuntimeError("X verification/CAPTCHA challenge detected — halting without bypass.")
            if state and state.get("ready"):
                break
        else:
            raise RuntimeError("Timed out waiting for X compose box on https://x.com/compose/post.")

        # Attach up to 4 images via DOM.setFileInputFiles (prefer modal dialog input over background timeline)
        if payload.image_paths:
            doc = await send("DOM.getDocument", {"depth": -1})
            root_id = doc["root"]["nodeId"]
            q = await send(
                "DOM.querySelector",
                {"nodeId": root_id, "selector": '[role="dialog"] input[data-testid="fileInput"]'},
            )
            input_id = q.get("nodeId")
            if not input_id:
                q_fb = await send(
                    "DOM.querySelector",
                    {"nodeId": root_id, "selector": 'input[data-testid="fileInput"]'},
                )
                input_id = q_fb.get("nodeId")
            if not input_id:
                raise RuntimeError("Could not locate X media file input element.")
            await send(
                "DOM.setFileInputFiles",
                {
                    "nodeId": input_id,
                    "files": [str(p.resolve()) for p in payload.image_paths[:4]],
                },
            )
            # Wait for media previews to finish uploading
            expected_n = len(payload.image_paths[:4])
            for _ in range(30):
                await asyncio.sleep(0.5)
                attached = await eval_js(
                    "document.querySelectorAll('[role=\"dialog\"] [data-testid=\"attachments\"] img').length"
                )
                if isinstance(attached, int) and attached >= expected_n:
                    break

        # Insert tweet text into Draft.js composer via Input.insertText
        await eval_js(
            "(() => { const el = document.querySelector('[data-testid=\"tweetTextarea_0\"]'); if (el) el.focus(); })()"
        )
        await send("Input.insertText", {"text": payload.text})
        await asyncio.sleep(0.8)

        # Click Post button
        clicked = await eval_js(
            """(() => {
              const btn = document.querySelector('[role="dialog"] [data-testid="tweetButton"]')
                || document.querySelector('[data-testid="tweetButton"]');
              if (!btn || btn.disabled || btn.getAttribute('aria-disabled') === 'true') return false;
              btn.click();
              return true;
            })()"""
        )
        if not clicked:
            raise RuntimeError("X Post button was disabled or missing after filling text and media.")

        # Wait for post confirmation and capture live status URL from profile
        await asyncio.sleep(4.0)
        await send("Page.navigate", {"url": "https://x.com/slopwowtoon"})
        for _ in range(16):
            await asyncio.sleep(0.6)
            found_url = await eval_js(
                f"""(() => {{
                  const needle = {json.dumps(f"EP.{payload.episode_number:02d}")};
                  for (const a of document.querySelectorAll('article[data-testid="tweet"]')) {{
                    const t = a.querySelector('[data-testid="tweetText"]')?.innerText || '';
                    if (t.includes(needle)) {{
                      const href = a.querySelector('a[href*="/status/"]')?.getAttribute('href') || '';
                      if (href) return 'https://x.com' + href;
                    }}
                  }}
                  return null;
                }})()"""
            )
            if found_url:
                return str(found_url)

        return "https://x.com/slopwowtoon"


def post_via_cdp(payload: XPostPayload, *, cdp_url: str | None = None) -> str:
    endpoint = (cdp_url or os.environ.get("SLOPTOON_X_CDP_URL") or "http://127.0.0.1:9222").strip()
    return asyncio.run(_cdp_post_single(payload, endpoint))


def publish_pending_to_x(
    project_root: Path,
    *,
    backend: Literal["auto", "api", "cdp"] = "auto",
    episode_ids: Sequence[str] | None = None,
    limit: int | None = None,
    delay_seconds: float = 15.0,
    dry_run: bool = False,
    cdp_url: str | None = None,
) -> list[dict[str, Any]]:
    """Publish pending English episodes to `@slopwowtoon` and persist each URL to `published_x.json`."""
    root = Path(project_root)
    queue = pending_x_episodes(root, episode_ids=episode_ids)
    if limit is not None and limit >= 0:
        queue = queue[:limit]

    if dry_run or not queue:
        return [p.to_dict() for p in queue]

    chosen: Literal["api", "cdp"]
    if backend == "auto":
        chosen = "api" if has_x_api_credentials() else "cdp"
    else:
        chosen = backend

    results: list[dict[str, Any]] = []
    for idx, payload in enumerate(queue):
        if idx > 0 and delay_seconds > 0:
            time.sleep(delay_seconds)
        tweet_url = (
            post_via_x_api(payload)
            if chosen == "api"
            else post_via_cdp(payload, cdp_url=cdp_url)
        )
        entry = record_published_x_episode(
            root,
            payload.episode_id,
            tweet_url,
            episode_number=payload.episode_number,
            title=payload.title,
            method=chosen,
        )
        results.append({"episode_id": payload.episode_id, **entry})
    return results
