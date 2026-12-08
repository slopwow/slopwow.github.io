"""Idempotent X (`@slopwowtoon`) episode publisher & persistent posting ledger.

Default publishing format — **Vertical-Scroll Webtoon Thread (`mode="thread"`)**:
- Tweet 1: Title + punchy hook + `(1/N) 🧵👇` + `page_1` (`900x1320`, uncropped full-size,
  ZERO external links for optimal X timeline reach).
- Middle tweet(s) `2..N-1`: `(k/N) 👇` + `page_k` (`900x1320`, seamless vertical scroll).
- Final tweet `N`: `(N/N)` + 6-language archive link + hashtags + final comic page `page_N`.

Also supports legacy single-post 4-image grid (`mode="single"`).

Supports three clean, policy-compliant publishing paths:
1. Official X API (`--backend api` using OAuth 1.0a env credentials `X_API_KEY`,
   `X_API_SECRET`, `X_ACCESS_TOKEN`, `X_ACCESS_TOKEN_SECRET` — works headlessly in CI).
2. Local Chrome CDP (`--backend cdp` connecting to an already-authenticated Chrome
   remote-debugging endpoint at `SLOPTOON_X_CDP_URL`, default `http://127.0.0.1:9222`,
   0 paid API cost; uses X's native `+ Add post` / `Post all` thread composer and
   immediately aborts on login wall or anti-bot challenge).
3. Agent `chrome-devtools` + `agent-desktop` MCP workflow (`--queue-json` to fetch pending
   thread payloads and `--record <ep_id> <tweet_url>` to commit each verified live root URL).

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
DEFAULT_X_MODE: Literal["thread", "single"] = "thread"
_URL_RE = re.compile(r"https?://\S+")
_PAGE_FILE_RE = re.compile(r"(?:^|\d+_)page_\d+\.(?:png|jpe?g|webp)$", re.IGNORECASE)
_CHALLENGE_RE = re.compile(
    r"(?:verify\s+your\s+identity|are\s+you\s+human|arkose|captcha|unusual\s+login|account\s+locked|suspicious\s+activity)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class XThreadTweet:
    """One tweet inside a vertical-scroll webtoon thread on X."""

    index: int
    total: int
    text: str
    weighted_chars: int
    image_path: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "total": self.total,
            "text": self.text,
            "weighted_chars": self.weighted_chars,
            "image_path": str(self.image_path) if self.image_path else None,
        }


@dataclass(frozen=True)
class XPostPayload:
    episode_id: str
    episode_number: int
    title: str
    text: str
    weighted_chars: int
    episode_url: str
    image_paths: tuple[Path, ...]
    mode: Literal["thread", "single"] = DEFAULT_X_MODE
    thread_tweets: tuple[XThreadTweet, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "episode_id": self.episode_id,
            "episode_number": self.episode_number,
            "title": self.title,
            "mode": self.mode,
            "text": self.text,
            "weighted_chars": self.weighted_chars,
            "episode_url": self.episode_url,
            "image_paths": [str(p) for p in self.image_paths],
            "thread_tweets": [t.to_dict() for t in self.thread_tweets],
        }


_PAGE_NUM_RE = re.compile(r"page_(\d+)\.(?:png|jpe?g|webp)$", re.IGNORECASE)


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


def _fit_hook_to_budget(
    header: str,
    hook: str,
    tail: str,
    *,
    max_chars: int = X_MAX_WEIGHTED_CHARS,
) -> str:
    """Assemble `header + hook + tail` within `max_chars` weighted X length."""
    def _assemble(body: str) -> str:
        return f"{header}\n\n{body}{tail}" if body else f"{header}{tail}"

    candidate = _assemble(hook)
    if x_weighted_length(candidate) <= max_chars:
        return candidate

    budget = max_chars - x_weighted_length(_assemble(""))
    if budget <= 10:
        trimmed = header[: max(20, max_chars - x_weighted_length(tail) - 2)].rstrip()
        return f"{trimmed}{tail}"

    words = hook.split()
    kept: list[str] = []
    for word in words:
        probe = (" ".join(kept + [word]) + "…").strip()
        if x_weighted_length(_assemble(probe)) <= max_chars:
            kept.append(word)
        else:
            break
    if kept:
        return _assemble(" ".join(kept).rstrip(".,;:- ") + "…")
    return _assemble(hook[: max(1, budget - 3)].rstrip() + "…")


def format_x_post_text(
    ep: EnEpisodeRecord,
    *,
    base_url: str = DEFAULT_ARCHIVE_BASE_URL,
    hashtags: str = DEFAULT_X_HASHTAGS,
) -> str:
    """Format a crisp <=280 weighted-char single X post matching `@slopwowtoon`'s house style."""
    clean_base = (base_url or DEFAULT_ARCHIVE_BASE_URL).strip().rstrip("/")
    ep_url = f"{clean_base}/en/episodes/{ep.episode_id}.html"
    header = f"EP.{ep.episode_number:02d} - {ep.title.strip()}"
    tail = f"\n\n{ep_url}\n{hashtags.strip()}" if hashtags.strip() else f"\n\n{ep_url}"
    hook = (ep.x_hook or ep.subtitle or "").strip()
    return _fit_hook_to_budget(header, hook, tail)


def format_x_thread(
    ep: EnEpisodeRecord,
    page_images: Sequence[Path],
    *,
    base_url: str = DEFAULT_ARCHIVE_BASE_URL,
    hashtags: str = DEFAULT_X_HASHTAGS,
) -> tuple[XThreadTweet, ...]:
    """Build a vertical-scroll webtoon thread (1 uncropped page per tweet; link only on final tweet)."""
    clean_base = (base_url or DEFAULT_ARCHIVE_BASE_URL).strip().rstrip("/")
    ep_url = f"{clean_base}/en/episodes/{ep.episode_id}.html"
    imgs = list(page_images)

    # Single-page edge fallback
    if len(imgs) <= 1:
        txt = format_x_post_text(ep, base_url=base_url, hashtags=hashtags)
        return (
            XThreadTweet(
                index=1,
                total=1,
                text=txt,
                weighted_chars=x_weighted_length(txt),
                image_path=imgs[0] if imgs else None,
            ),
        )

    total = len(imgs)
    header = f"EP.{ep.episode_number:02d} - {ep.title.strip()}"
    hook = (ep.x_hook or ep.subtitle or "").strip()
    # Tweet 1: Hook + Page 1, ZERO external links for maximum timeline reach
    t1_text = _fit_hook_to_budget(header, hook, f"\n\n(1/{total}) 🧵👇")

    tweets: list[XThreadTweet] = [
        XThreadTweet(
            index=1,
            total=total,
            text=t1_text,
            weighted_chars=x_weighted_length(t1_text),
            image_path=imgs[0],
        )
    ]

    # Middle pages: minimal scroll cue so pages flow vertically like a webtoon
    for pos in range(2, total):
        mid_txt = f"({pos}/{total}) 👇"
        tweets.append(
            XThreadTweet(
                index=pos,
                total=total,
                text=mid_txt,
                weighted_chars=x_weighted_length(mid_txt),
                image_path=imgs[pos - 1],
            )
        )

    # Final page: finale panel + 6-language archive link + hashtags
    tag_line = f"\n\n{hashtags.strip()}" if hashtags.strip() else ""
    fin_txt = f"({total}/{total}) Read free in 6 languages (EN/DE/FR/ES/ZH/KO):\n{ep_url}{tag_line}"
    if x_weighted_length(fin_txt) > X_MAX_WEIGHTED_CHARS:
        fin_txt = f"({total}/{total}) Read all strips:\n{ep_url}{tag_line}"
    tweets.append(
        XThreadTweet(
            index=total,
            total=total,
            text=fin_txt,
            weighted_chars=x_weighted_length(fin_txt),
            image_path=imgs[-1],
        )
    )
    return tuple(tweets)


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
    mode: Literal["thread", "single"] = DEFAULT_X_MODE,
    published_at: str | None = None,
) -> dict[str, Any]:
    """Record a verified live X post/thread root URL in `data/x_kit/published_x.json`."""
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
        "mode": mode,
    }
    posts[episode_id] = entry
    save_x_ledger(root, posts)
    return entry


def _page_sort_key(path: Path) -> tuple[int, str]:
    m = _PAGE_NUM_RE.search(path.name)
    return (int(m.group(1)) if m else 9999, path.name.lower())


def resolve_x_thread_pages(project_root: Path, ep: EnEpisodeRecord) -> tuple[Path, ...]:
    """Return ordered comic page images only (`1_page_1.*` .. `N_page_N.*`, excluding CTA card)."""
    root = Path(project_root)
    pack_dir = root / "data" / "x_kit" / "posts" / ep.episode_id
    if pack_dir.exists():
        pages = sorted(
            (
                p for p in pack_dir.iterdir()
                if p.is_file() and _PAGE_FILE_RE.match(p.name)
            ),
            key=_page_sort_key,
        )
        if pages:
            return tuple(pages)

    fallback = [root / rel for rel in ep.page_images_rel if (root / rel).exists()]
    if not fallback and (root / ep.full_image_rel).exists():
        fallback = [root / ep.full_image_rel]
    return tuple(fallback)


def resolve_x_pack_images(project_root: Path, ep: EnEpisodeRecord) -> tuple[Path, ...]:
    """Return up to 4 ordered swipe images for legacy single-post mode (`1_page_1.*` .. `4_follow_cta.png`)."""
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
    mode: Literal["thread", "single"] = DEFAULT_X_MODE,
) -> XPostPayload:
    clean_base = (base_url or DEFAULT_ARCHIVE_BASE_URL).strip().rstrip("/")
    page_images = resolve_x_thread_pages(project_root, ep)
    thread_tweets = format_x_thread(ep, page_images, base_url=base_url)

    if mode == "thread":
        images = page_images
        text = thread_tweets[0].text
    else:
        images = resolve_x_pack_images(project_root, ep)
        text = format_x_post_text(ep, base_url=base_url)

    return XPostPayload(
        episode_id=ep.episode_id,
        episode_number=ep.episode_number,
        title=ep.title,
        text=text,
        weighted_chars=x_weighted_length(text),
        episode_url=f"{clean_base}/en/episodes/{ep.episode_id}.html",
        image_paths=images,
        mode=mode,
        thread_tweets=thread_tweets,
    )


def pending_x_episodes(
    project_root: Path,
    *,
    episode_ids: Sequence[str] | None = None,
    include_published: bool = False,
    base_url: str = DEFAULT_ARCHIVE_BASE_URL,
    mode: Literal["thread", "single"] = DEFAULT_X_MODE,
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
        queue.append(build_x_post_payload(root, rec, base_url=base_url, mode=mode))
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


def _upload_media_v1(
    client: httpx.Client,
    img_path: Path,
    *,
    ck: str,
    cs: str,
    tk: str,
    ts: str,
) -> str:
    upload_url = "https://upload.twitter.com/1.1/media/upload.json"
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
    return str(resp.json()["media_id_string"])


def post_via_x_api(payload: XPostPayload, *, client: httpx.Client | None = None) -> str:
    """Publish a vertical-scroll thread (or legacy single post) via official X API OAuth 1.0a."""
    ck = (os.environ.get("X_API_KEY") or "").strip()
    cs = (os.environ.get("X_API_SECRET") or "").strip()
    tk = (os.environ.get("X_ACCESS_TOKEN") or "").strip()
    ts = (os.environ.get("X_ACCESS_TOKEN_SECRET") or "").strip()
    if not (ck and cs and tk and ts):
        raise RuntimeError(
            "Missing X API credentials (X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET)."
        )

    tweet_url_ep = "https://api.x.com/2/tweets"

    def _run(http_client: httpx.Client) -> str:
        if payload.mode == "thread" and payload.thread_tweets:
            root_id = ""
            prev_id = ""
            for item in payload.thread_tweets:
                body: dict[str, Any] = {"text": item.text}
                if item.image_path and item.image_path.exists():
                    mid = _upload_media_v1(http_client, item.image_path, ck=ck, cs=cs, tk=tk, ts=ts)
                    body["media"] = {"media_ids": [mid]}
                if prev_id:
                    body["reply"] = {"in_reply_to_tweet_id": prev_id}
                auth_t = _oauth1_header(
                    "POST", tweet_url_ep, consumer_key=ck, consumer_secret=cs, token=tk, token_secret=ts
                )
                t_resp = http_client.post(
                    tweet_url_ep,
                    headers={"Authorization": auth_t, "Content-Type": "application/json"},
                    json=body,
                )
                t_resp.raise_for_status()
                cur_id = str(t_resp.json()["data"]["id"])
                if not root_id:
                    root_id = cur_id
                prev_id = cur_id
            return f"https://x.com/slopwowtoon/status/{root_id}"

        media_ids = [
            _upload_media_v1(http_client, img_path, ck=ck, cs=cs, tk=tk, ts=ts)
            for img_path in payload.image_paths[:4]
        ]
        body_single: dict[str, Any] = {"text": payload.text}
        if media_ids:
            body_single["media"] = {"media_ids": media_ids}
        auth_t = _oauth1_header(
            "POST", tweet_url_ep, consumer_key=ck, consumer_secret=cs, token=tk, token_secret=ts
        )
        t_resp = http_client.post(
            tweet_url_ep,
            headers={"Authorization": auth_t, "Content-Type": "application/json"},
            json=body_single,
        )
        t_resp.raise_for_status()
        tweet_id = str(t_resp.json()["data"]["id"])
        return f"https://x.com/slopwowtoon/status/{tweet_id}"

    if client is not None:
        return _run(client)
    with httpx.Client(timeout=45.0) as owned_client:
        return _run(owned_client)


# ---------------------------------------------------------------------------
# Backend 2: Zero-Cost Local Chrome CDP Automation (`websockets` + `httpx`)
# ---------------------------------------------------------------------------

async def _cdp_post_payload(payload: XPostPayload, cdp_http_url: str) -> str:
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

        async def attach_files_to_last_input(files: list[Path], expected_total_imgs: int) -> None:
            doc = await send("DOM.getDocument", {"depth": -1})
            root_id = doc["root"]["nodeId"]
            q_dialog = await send(
                "DOM.querySelectorAll",
                {"nodeId": root_id, "selector": '[role="dialog"] input[data-testid="fileInput"]'},
            )
            node_ids = q_dialog.get("nodeIds") or []
            if not node_ids:
                q_all = await send(
                    "DOM.querySelectorAll",
                    {"nodeId": root_id, "selector": 'input[data-testid="fileInput"]'},
                )
                node_ids = q_all.get("nodeIds") or []
            if not node_ids:
                raise RuntimeError("Could not locate X media file input element.")
            await send(
                "DOM.setFileInputFiles",
                {
                    "nodeId": node_ids[-1],
                    "files": [str(p.resolve()) for p in files],
                },
            )
            for _ in range(30):
                await asyncio.sleep(0.5)
                attached = await eval_js(
                    "document.querySelectorAll('[role=\"dialog\"] [data-testid=\"attachments\"] img').length"
                )
                if isinstance(attached, int) and attached >= expected_total_imgs:
                    break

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

        if payload.mode == "thread" and payload.thread_tweets:
            total_attached = 0
            for idx, item in enumerate(payload.thread_tweets):
                if idx > 0:
                    added = await eval_js(
                        """(() => {
                          const addBtn = document.querySelector('[role="dialog"] [data-testid="addButton"]')
                            || document.querySelector('[data-testid="addButton"]');
                          if (!addBtn) return false;
                          addBtn.click();
                          return true;
                        })()"""
                    )
                    if not added:
                        raise RuntimeError(f"Could not find X '+ Add post' button for thread item {idx + 1}.")
                    for _ in range(16):
                        await asyncio.sleep(0.25)
                        ready_next = await eval_js(
                            f"Boolean(document.querySelector('[data-testid=\"tweetTextarea_{idx}\"]'))"
                        )
                        if ready_next:
                            break

                await eval_js(
                    f"(() => {{ const el = document.querySelector('[data-testid=\"tweetTextarea_{idx}\"]'); if (el) el.focus(); }})()"
                )
                await send("Input.insertText", {"text": item.text})
                await asyncio.sleep(0.4)
                if item.image_path and item.image_path.exists():
                    total_attached += 1
                    await attach_files_to_last_input([item.image_path], total_attached)
        else:
            if payload.image_paths:
                await attach_files_to_last_input(list(payload.image_paths[:4]), len(payload.image_paths[:4]))
            await eval_js(
                "(() => { const el = document.querySelector('[data-testid=\"tweetTextarea_0\"]'); if (el) el.focus(); })()"
            )
            await send("Input.insertText", {"text": payload.text})
            await asyncio.sleep(0.8)

        # Click Post / Post all button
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

        # Capture toast link or profile root post URL
        for _ in range(16):
            await asyncio.sleep(0.5)
            toast_url = await eval_js(
                """(() => {
                  const a = document.querySelector('[data-testid="toast"] a[href*="/status/"]');
                  return a ? 'https://x.com' + a.getAttribute('href') : null;
                })()"""
            )
            if toast_url:
                return str(toast_url)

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
    return asyncio.run(_cdp_post_payload(payload, endpoint))


def publish_pending_to_x(
    project_root: Path,
    *,
    backend: Literal["auto", "api", "cdp"] = "auto",
    mode: Literal["thread", "single"] = DEFAULT_X_MODE,
    episode_ids: Sequence[str] | None = None,
    limit: int | None = None,
    delay_seconds: float = 15.0,
    dry_run: bool = False,
    cdp_url: str | None = None,
) -> list[dict[str, Any]]:
    """Publish pending English episodes to `@slopwowtoon` and persist each root URL to `published_x.json`."""
    root = Path(project_root)
    queue = pending_x_episodes(root, episode_ids=episode_ids, mode=mode)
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
            mode=mode,
        )
        results.append({"episode_id": payload.episode_id, **entry})
    return results
