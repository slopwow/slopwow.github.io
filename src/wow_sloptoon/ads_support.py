"""Ad-network readiness, localized policy pages (`about.html` / `privacy.html`),
and flagship 6-language root portal (`site/index.html`) for SlopWowToon.

Design principles:
- Config-driven via `data/ads_config.json` (and optional `SLOPTOON_ADS_PROVIDER` /
  `SLOPTOON_ADSENSE_CLIENT` environment overrides).
- Zero-clutter default (`provider: "none"`): ad containers remain `hidden` (0px height)
  until an ad provider or sponsor is explicitly enabled — never emits broken empty boxes.
- Full ad-network compliance across all 6 languages (`en`, `de`, `fr`, `es`, `zh`, `ko`):
  dedicated `about.html`, `privacy.html` (GDPR/CCPA/cookie & ad partner notice),
  automatic `ads.txt` emission when an AdSense publisher ID is configured, and
  non-intrusive ad slots placed strictly outside comic artwork panels.
"""

from __future__ import annotations

import html
import json
import os
import re
from pathlib import Path
from typing import Any, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field

_PUB_ID_RE = re.compile(r"^ca-pub-(\d{10,20})$")


class SponsorCardConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label: str = "Sponsor"
    title: str = ""
    body: str = ""
    cta: str = ""
    url: str = ""


class AdsConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    provider: Literal["none", "adsense", "sponsor"] = "none"
    adsense_client: str = ""
    adsense_auto_ads: bool = False
    slots: dict[str, str] = Field(
        default_factory=lambda: {"archive_bottom": "", "reader_bottom": ""}
    )
    sponsor: SponsorCardConfig = Field(default_factory=SponsorCardConfig)


def load_ads_config(data_root: Path | None = None) -> AdsConfig:
    """Load `data/ads_config.json` if present, applying safe environment overrides."""
    raw: dict[str, Any] = {}
    if data_root is not None:
        cfg_path = Path(data_root) / "ads_config.json"
        if cfg_path.exists():
            try:
                loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw = loaded
            except Exception:
                raw = {}

    env_provider = (os.environ.get("SLOPTOON_ADS_PROVIDER") or "").strip().lower()
    if env_provider in {"none", "adsense", "sponsor"}:
        raw["provider"] = env_provider
    env_client = (os.environ.get("SLOPTOON_ADSENSE_CLIENT") or "").strip()
    if env_client:
        raw["adsense_client"] = env_client

    return AdsConfig.model_validate(raw)


def render_ads_txt(cfg: AdsConfig) -> str | None:
    """Return IAB `ads.txt` content when a valid AdSense publisher ID is configured."""
    m = _PUB_ID_RE.match((cfg.adsense_client or "").strip())
    if not m:
        return None
    return f"google.com, pub-{m.group(1)}, DIRECT, f08c47fec0942fa0\n"


def render_ads_head_tags(cfg: AdsConfig) -> str:
    """Emit Google AdSense verification meta + async script when `provider == 'adsense'`."""
    client = (cfg.adsense_client or "").strip()
    if cfg.provider != "adsense" or not _PUB_ID_RE.match(client):
        return ""
    esc = html.escape(client)
    return "\n".join(
        [
            f'  <meta name="google-adsense-account" content="{esc}">',
            f'  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={esc}" crossorigin="anonymous"></script>',
        ]
    )


def render_ad_slot_html(
    slot_name: str,
    cfg: AdsConfig,
    *,
    label: str = "Advertisement",
) -> str:
    """Render a non-intrusive, zero-CLS ad container outside comic panels."""
    slot_esc = html.escape(slot_name)
    label_esc = html.escape(label)

    if cfg.provider == "adsense" and _PUB_ID_RE.match((cfg.adsense_client or "").strip()):
        slot_id = (cfg.slots.get(slot_name) or "").strip()
        if slot_id:
            client_esc = html.escape(cfg.adsense_client.strip())
            sid_esc = html.escape(slot_id)
            return (
                f'<aside class="slop-ad-slot slop-ad-slot--active" data-ad-slot="{slot_esc}" aria-label="{label_esc}">'
                f'<span class="slop-ad-label">{label_esc}</span>'
                f'<ins class="adsbygoogle" style="display:block" data-ad-client="{client_esc}" '
                f'data-ad-slot="{sid_esc}" data-ad-format="auto" data-full-width-responsive="true"></ins>'
                f'<script>(adsbygoogle = window.adsbygoogle || []).push({{}});</script>'
                f"</aside>"
            )

    if cfg.provider == "sponsor" and cfg.sponsor.title.strip() and cfg.sponsor.url.strip():
        sp = cfg.sponsor
        sp_label = html.escape(sp.label.strip() or label)
        cta = html.escape(sp.cta.strip() or "Learn more")
        return (
            f'<aside class="slop-ad-slot slop-ad-slot--sponsor" data-ad-slot="{slot_esc}" aria-label="{sp_label}">'
            f'<a class="sponsor-card" href="{html.escape(sp.url.strip())}" target="_blank" rel="sponsored noopener noreferrer">'
            f'<span class="slop-ad-label">{sp_label}</span>'
            f'<strong class="sponsor-title">{html.escape(sp.title.strip())}</strong>'
            f'<span class="sponsor-body">{html.escape(sp.body.strip())}</span>'
            f'<span class="sponsor-cta">{cta} →</span>'
            f"</a></aside>"
        )

    return f'<aside class="slop-ad-slot" data-ad-slot="{slot_esc}" aria-label="{label_esc}" hidden></aside>'


ADS_AND_POLICY_CSS = """
/* ---------- Ad-Ready Slots, Editorial Episode Notes & Policy Pages ---------- */
.slop-ad-slot {
  margin: 28px auto;
  max-width: 900px;
}

.slop-ad-slot[hidden] {
  display: none !important;
}

.slop-ad-slot--active {
  min-height: 110px;
  padding: 12px 16px 16px;
  border: 1px solid var(--border, #e5e5e2);
  border-radius: var(--r-ctrl, 4px);
  background: var(--surface, #f5f5f3);
  text-align: center;
}

.slop-ad-label {
  display: block;
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 11px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--muted, #5c5f66);
  margin-bottom: 8px;
}

.sponsor-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 18px 22px;
  border: 1.5px solid var(--ink, #141414);
  border-radius: var(--r-ctrl, 4px);
  background: #ffffff;
  color: var(--ink, #141414);
  text-decoration: none;
  transition: background-color 0.15s ease;
}

.sponsor-card:hover {
  background: var(--surface, #f5f5f3);
}

.sponsor-title {
  font-size: 16px;
  font-weight: 600;
}

.sponsor-body {
  font-size: 14px;
  color: var(--muted, #5c5f66);
  line-height: 1.55;
}

.sponsor-cta {
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 13px;
  color: var(--accent, #1a4be0);
  margin-top: 2px;
}

.episode-notes-card {
  margin: 24px 0 0;
  padding: 20px 24px;
  border: 1px solid var(--border, #e5e5e2);
  border-radius: var(--r-panel, 2px);
  background: var(--surface, #f5f5f3);
}

.episode-notes-kicker {
  margin: 0 0 8px;
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 12px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--muted, #5c5f66);
}

.episode-notes-body {
  margin: 0 0 10px;
  font-size: 15px;
  line-height: 1.65;
  color: var(--ink, #141414);
}

.episode-notes-cast {
  margin: 0;
  font-size: 13px;
  color: var(--muted, #5c5f66);
}

.policy-wrap {
  max-width: 760px;
  margin: 0 auto;
  padding: 48px 20px 72px;
}

.policy-kicker {
  margin: 0 0 10px;
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 12px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--muted, #5c5f66);
}

.policy-h1 {
  margin: 0 0 18px;
  font-family: var(--font-display, sans-serif);
  font-size: clamp(28px, 4vw, 40px);
  line-height: 1.15;
  letter-spacing: -0.03em;
  color: var(--ink, #141414);
}

.policy-lead {
  margin: 0 0 32px;
  font-size: 16px;
  line-height: 1.65;
  color: var(--muted, #5c5f66);
}

.policy-section {
  padding-top: 22px;
  margin-top: 22px;
  border-top: 1px solid var(--border, #e5e5e2);
}

.policy-section h2 {
  margin: 0 0 10px;
  font-size: 19px;
  font-weight: 600;
  color: var(--ink, #141414);
}

.policy-section p {
  margin: 0 0 12px;
  font-size: 15px;
  line-height: 1.7;
  color: var(--ink, #141414);
}

.policy-section a {
  color: var(--accent, #1a4be0);
  text-decoration: underline;
  text-underline-offset: 3px;
}
"""


POLICY_COPY: dict[str, dict[str, Any]] = {
    "en": {
        "about_link": "About",
        "privacy_link": "Privacy",
        "ad_label": "Advertisement",
        "notes_kicker": "Strip notes",
        "notes_cast_label": "Featured cast",
        "about_title": "About SlopWowToon",
        "about_kicker": "ABOUT & CONTACT",
        "about_lead": "SlopWowToon is an independent six-panel fantasy MMO comedy webcomic published simultaneously in six languages.",
        "about_sections": [
            (
                "What We Make",
                "Every strip distills classic dungeon chaos, loot-roll betrayal, and open-world PvP blunders into crisp 4–7 panel chibi comics drawn on pure white manga paper. Each story is natively adapted for English, German, French, Spanish, Traditional Chinese, and Korean players.",
            ),
            (
                "Unofficial Fan Parody",
                "SlopWowToon is an unofficial fan-made parody project inspired by classic Azeroth adventures. All characters, gags, and scenarios are anonymized original scripts with no affiliation to or endorsement by Blizzard Entertainment.",
            ),
            (
                "Contact & Inquiries",
                "For feedback, sponsorship inquiries, or takedown requests, reach out on X at @slopwowtoon (https://x.com/slopwowtoon).",
            ),
        ],
        "privacy_title": "Privacy Policy",
        "privacy_kicker": "PRIVACY & COOKIES",
        "privacy_lead": "SlopWowToon is a static reader webcomic archive designed for minimal data collection and transparent advertising disclosures.",
        "privacy_sections": [
            (
                "Local Browser Storage",
                "We use your browser's localStorage solely to remember your preferred language edition and which comic strips you have already read. This information stays on your device and is never sent to our servers.",
            ),
            (
                "Advertising & Third-Party Cookies",
                "When display advertising (such as Google AdSense or partner networks) is active on this site, third-party vendors may use cookies to serve relevant ads based on prior visits. You can opt out of personalized advertising anytime via Google Ad Settings (https://adssettings.google.com/) or aboutads.info.",
            ),
            (
                "Hosting & External Links",
                "This static website is hosted on GitHub Pages, which may record standard web server access logs (such as IP address and user agent) for security and reliability. Outbound links to X (@slopwowtoon) follow their respective privacy policies.",
            ),
            (
                "Contact",
                "Questions regarding privacy or data requests may be sent via X (@slopwowtoon).",
            ),
        ],
    },
    "de": {
        "about_link": "Über uns",
        "privacy_link": "Datenschutz",
        "ad_label": "Anzeige",
        "notes_kicker": "Strip-Notizen",
        "notes_cast_label": "Charaktere",
        "about_title": "Über SlopWowToon",
        "about_kicker": "ÜBER UNS & KONTAKT",
        "about_lead": "SlopWowToon ist ein unabhängiger Sechs-Panel-MMO-Comedy-Webcomic, der gleichzeitig in sechs Sprachen erscheint.",
        "about_sections": [
            (
                "Was wir machen",
                "Jeder Strip verwandelt klassisches Dungeon-Chaos, Würfel-Dramen und Open-World-PvP-Pannen in kompakte Chibi-Comics auf reinweißem Papier — sprachlich echt angepasst für Deutsch, Englisch, Französisch, Spanisch, Traditionelles Chinesisch und Koreanisch.",
            ),
            (
                "Inoffizielle Fan-Parodie",
                "SlopWowToon ist ein inoffizielles Fan-Parodieprojekt rund um klassische Azeroth-Abenteuer. Alle Geschichten sind anonymisierte Eigenkreationen ohne Verbindung zu Blizzard Entertainment.",
            ),
            (
                "Kontakt",
                "Für Feedback, Kooperationen oder Löschanfragen erreichst du uns über X unter @slopwowtoon.",
            ),
        ],
        "privacy_title": "Datenschutzerklärung",
        "privacy_kicker": "DATENSCHUTZ & COOKIES",
        "privacy_lead": "SlopWowToon ist ein statisches Webcomic-Archiv mit minimaler Datennutzung und transparenter Werbe-Offenlegung.",
        "privacy_sections": [
            (
                "Lokaler Browserspeicher (localStorage)",
                "Wir speichern ausschließlich deine gewählte Sprachausgabe und gelesene Episoden lokal in deinem Browser. Diese Daten verlassen dein Gerät nicht.",
            ),
            (
                "Werbung & Cookies von Drittanbietern",
                "Sofern Werbenetzwerke (wie Google AdSense) auf dieser Seite aktiviert sind, können Drittanbieter Cookies verwenden, um Anzeigen auszuliefern. Personalisierte Werbung kannst du jederzeit unter adssettings.google.com deaktivieren.",
            ),
            (
                "Hosting & Kontakt",
                "Diese statische Website wird über GitHub Pages bereitgestellt. Datenschutzanfragen können jederzeit über X (@slopwowtoon) gestellt werden.",
            ),
        ],
    },
    "fr": {
        "about_link": "À propos",
        "privacy_link": "Confidentialité",
        "ad_label": "Publicité",
        "notes_kicker": "Notes de l'épisode",
        "notes_cast_label": "Personnages",
        "about_title": "À propos de SlopWowToon",
        "about_kicker": "À PROPOS & CONTACT",
        "about_lead": "SlopWowToon est un webcomic humoristique MMO indépendant en six cases, publié simultanément en six langues.",
        "about_sections": [
            (
                "Notre démarche",
                "Chaque planche transforme les catastrophes de donjon, les drames de butin et le PvP sauvage en BD chibi sur fond blanc, adaptées dans le vrai argot des joueurs en français, anglais, allemand, espagnol, chinois traditionnel et coréen.",
            ),
            (
                "Parodie de fan non officielle",
                "SlopWowToon est un projet parodique indépendant sans affiliation ni approbation de Blizzard Entertainment.",
            ),
            (
                "Contact",
                "Pour toute question, partenariat ou demande de retrait, contactez-nous sur X : @slopwowtoon.",
            ),
        ],
        "privacy_title": "Politique de confidentialité",
        "privacy_kicker": "CONFIDENTIALITÉ & COOKIES",
        "privacy_lead": "SlopWowToon est une archive statique conçue pour collecter le strict minimum de données.",
        "privacy_sections": [
            (
                "Stockage local du navigateur",
                "Le site utilise uniquement localStorage pour mémoriser votre langue préférée et les épisodes déjà lus. Ces données restent sur votre appareil.",
            ),
            (
                "Publicité et cookies tiers",
                "Lorsque des régies publicitaires (comme Google AdSense) sont actives, des fournisseurs tiers peuvent utiliser des cookies pour diffuser des annonces. Vous pouvez désactiver la publicité personnalisée via adssettings.google.com.",
            ),
            (
                "Hébergement et contact",
                "Ce site statique est hébergé sur GitHub Pages. Pour toute demande liée à la confidentialité, contactez @slopwowtoon sur X.",
            ),
        ],
    },
    "es": {
        "about_link": "Acerca de",
        "privacy_link": "Privacidad",
        "ad_label": "Publicidad",
        "notes_kicker": "Notas del episodio",
        "notes_cast_label": "Personajes",
        "about_title": "Acerca de SlopWowToon",
        "about_kicker": "ACERCA DE Y CONTACTO",
        "about_lead": "SlopWowToon es un webcómic independiente de comedia MMO en seis viñetas publicado a la vez en seis idiomas.",
        "about_sections": [
            (
                "Qué creamos",
                "Cada tira convierte el caos clásico de mazmorras, robos de botín y duelos PvP en viñetas chibi limpias, adaptadas con la jerga real de jugadores en español, inglés, alemán, francés, chino tradicional y coreano.",
            ),
            (
                "Parodia no oficial de fans",
                "SlopWowToon es una obra paródica independiente inspirada en aventuras clásicas de Azeroth, sin afiliación con Blizzard Entertainment.",
            ),
            (
                "Contacto",
                "Para comentarios, patrocinios o solicitudes de retirada, escríbenos en X: @slopwowtoon.",
            ),
        ],
        "privacy_title": "Política de privacidad",
        "privacy_kicker": "PRIVACIDAD Y COOKIES",
        "privacy_lead": "SlopWowToon es un archivo web estático diseñado para recopilar el mínimo de datos posible.",
        "privacy_sections": [
            (
                "Almacenamiento local",
                "Utilizamos localStorage únicamente para recordar tu idioma preferido y qué tiras ya has leído. Esta información permanece en tu dispositivo.",
            ),
            (
                "Publicidad y cookies de terceros",
                "Cuando la publicidad gráfica (como Google AdSense) está activa, los proveedores externos pueden usar cookies para mostrar anuncios relevantes. Puedes gestionar tus preferencias en adssettings.google.com.",
            ),
            (
                "Alojamiento y contacto",
                "Este sitio estático se aloja en GitHub Pages. Para consultas de privacidad, contacta a @slopwowtoon en X.",
            ),
        ],
    },
    "zh": {
        "about_link": "關於本站",
        "privacy_link": "隱私權政策",
        "ad_label": "贊助廣告",
        "notes_kicker": "本話簡介",
        "notes_cast_label": "登場角色",
        "about_title": "關於 SlopWowToon",
        "about_kicker": "關於本站與聯絡方式",
        "about_lead": "SlopWowToon 是以六種語言同步連載的原創六格經典魔獸喜劇漫畫站。",
        "about_sections": [
            (
                "創作理念",
                "我們將經典副本翻車、骰裝修羅場與野外 PvP 爆笑日常繪製成純白分鏡二頭身 Q 版漫畫，並以台港、歐美、韓服真實玩家口吻同步在地化呈現。",
            ),
            (
                "非官方同人二創聲明",
                "SlopWowToon 為獨立非官方同人惡搞漫畫，所有角色與劇情皆為匿名原創改編，與 Blizzard Entertainment 無任何關聯。",
            ),
            (
                "聯絡方式",
                "合作洽詢、讀者回饋或版權下架申請，請透過 X 官方帳號 @slopwowtoon 聯繫。",
            ),
        ],
        "privacy_title": "隱私權政策",
        "privacy_kicker": "隱私權與 Cookie 說明",
        "privacy_lead": "SlopWowToon 為純靜態漫畫閱讀網站，僅於瀏覽器端儲存最少必要資訊。",
        "privacy_sections": [
            (
                "瀏覽器本機儲存（localStorage）",
                "本站僅使用瀏覽器 localStorage 記住您選擇的語言版本與已閱讀集數，不會將此資料傳送至任何伺服器。",
            ),
            (
                "廣告與第三方 Cookie",
                "當本站啟用廣告服務（如 Google AdSense 或合作夥伴聯播網）時，第三方供應商可能會透過 Cookie 顯示相關廣告。您隨時可在 Google 廣告設定（adssettings.google.com）關閉個人化廣告。",
            ),
            (
                "網站託管與聯絡",
                "本站託管於 GitHub Pages。如有任何隱私權疑問，請透過 X（@slopwowtoon）聯繫我們。",
            ),
        ],
    },
    "ko": {
        "about_link": "소개",
        "privacy_link": "개인정보처리방침",
        "ad_label": "광고",
        "notes_kicker": "에피소드 노트",
        "notes_cast_label": "출연 캐스트",
        "about_title": "SlopWowToon 소개",
        "about_kicker": "소개 및 문의",
        "about_lead": "SlopWowToon은 와우 포에버(Classic+) 모험담을 6개국어로 동시 연재하는 6컷 SD 웹툰 아카이브입니다.",
        "about_sections": [
            (
                "연재 소개",
                "인던 전멸, 주사위 분쟁, 필드 PvP 역관광 등 아제로스의 유쾌한 순간을 2~2.5등신 SD 9인 캐스트와 순백 분량으로 그려 영어·독일어·프랑스어·스페인어·번체중문·한국어 6개국에 동시 공개합니다.",
            ),
            (
                "비공식 팬 패러디 고지",
                "SlopWowToon은 비공식 팬메이드 패러디 웹툰이며, 모든 에피소드는 익명 각색 창작물입니다. Blizzard Entertainment와 공식적인 제휴·후원 관계가 없습니다.",
            ),
            (
                "문의 및 협업",
                "제보, 광고·스폰서 문의, 삭제 요청은 공식 X 계정(@slopwowtoon)으로 연락해 주세요.",
            ),
        ],
        "privacy_title": "개인정보처리방침",
        "privacy_kicker": "개인정보 및 쿠키 안내",
        "privacy_lead": "SlopWowToon은 최소한의 브라우저 저장소만 사용하는 정적 웹툰 아카이브입니다.",
        "privacy_sections": [
            (
                "브라우저 로컬 저장소(localStorage)",
                "본 사이트는 선호 언어와 이미 읽은 에피소드 표시를 위해 브라우저 localStorage만 사용하며, 해당 정보는 기기 내부에만 저장되고 외부 서버로 전송되지 않습니다.",
            ),
            (
                "광고 및 제3자 쿠키 안내",
                "사이트에 디스플레이 광고(Google AdSense 등)가 활성화될 경우 제3자 광고 사업자가 맞춤형 광고 제공을 위해 쿠키를 사용할 수 있습니다. 이용자는 Google 광고 설정(adssettings.google.com)에서 언제든지 맞춤형 광고를 해제할 수 있습니다.",
            ),
            (
                "호스팅 및 문의",
                "본 정적 웹사이트는 GitHub Pages에서 호스팅됩니다. 개인정보 관련 문의는 X(@slopwowtoon)로 연락해 주세요.",
            ),
        ],
    },
}


def render_episode_notes_html(
    locale_code: str,
    *,
    title: str,
    subtitle: str,
    cast_names: list[str],
    cut_count: int,
) -> str:
    """Render a compact semantic text summary below the comic stage (SEO & ad-network text value)."""
    copy = POLICY_COPY.get(locale_code, POLICY_COPY["en"])
    kicker = html.escape(copy["notes_kicker"])
    cast_lbl = html.escape(copy["notes_cast_label"])
    cast_joined = html.escape(", ".join(cast_names)) if cast_names else "SlopWowToon Cast"
    return (
        f'<section class="episode-notes-card" aria-label="{kicker}">'
        f'<p class="episode-notes-kicker">{kicker}</p>'
        f'<p class="episode-notes-body"><strong>{html.escape(title)}</strong> — {html.escape(subtitle)}</p>'
        f'<p class="episode-notes-cast">{cast_lbl}: {cast_joined} · {cut_count} panels</p>'
        f"</section>"
    )


def render_policy_page_html(
    *,
    page_kind: Literal["about", "privacy"],
    html_lang: str,
    locale_code: str,
    site_name: str,
    head_meta_html: str,
    head_assets_html: str,
    nav_html: str,
    footer_html: str,
    en_js_src: str,
    embedded_json: str,
) -> str:
    """Render a localized Sheet & Ink `about.html` or `privacy.html` page."""
    copy = POLICY_COPY.get(locale_code, POLICY_COPY["en"])
    title = copy["about_title"] if page_kind == "about" else copy["privacy_title"]
    kicker = copy["about_kicker"] if page_kind == "about" else copy["privacy_kicker"]
    lead = copy["about_lead"] if page_kind == "about" else copy["privacy_lead"]
    sections = copy["about_sections"] if page_kind == "about" else copy["privacy_sections"]

    blocks = []
    for heading, body in sections:
        linked_body = html.escape(body)
        linked_body = linked_body.replace(
            "@slopwowtoon",
            '<a href="https://x.com/slopwowtoon" target="_blank" rel="noopener noreferrer">@slopwowtoon</a>',
        )
        linked_body = linked_body.replace(
            "adssettings.google.com",
            '<a href="https://adssettings.google.com/" target="_blank" rel="noopener noreferrer">adssettings.google.com</a>',
        )
        blocks.append(
            f'<section class="policy-section"><h2>{html.escape(heading)}</h2><p>{linked_body}</p></section>'
        )

    return f"""<!DOCTYPE html>
<html lang="{html.escape(html_lang)}" data-type="product">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{html.escape(title)} · {html.escape(site_name)}</title>
{head_meta_html}
{head_assets_html}
</head>
<body data-page="{page_kind}">
  {nav_html}
  <main id="main-content" class="en-main">
    <article class="policy-wrap">
      <p class="policy-kicker">{html.escape(kicker)}</p>
      <h1 class="policy-h1">{html.escape(title)}</h1>
      <p class="policy-lead">{html.escape(lead)}</p>
      {''.join(blocks)}
    </article>
  </main>
  {footer_html}
  <script>window.__SLOPWOW_EN__ = {embedded_json};</script>
  <script src="{html.escape(en_js_src)}"></script>
</body>
</html>
"""


def render_flagship_root_html(
    *,
    base_url: str,
    episode_count: int,
    en_css_qs: str,
    ads_cfg: AdsConfig,
    locales: Mapping[str, Any],
    locale_order: tuple[str, ...],
) -> str:
    """Render the flagship `site/index.html` front door: smart language auto-router + Sheet & Ink 6-language portal."""
    from wow_sloptoon.global_editions import render_hreflang_links

    clean_base = (base_url or "").strip().rstrip("/")
    canonical_url = f"{clean_base}/" if clean_base else "./"
    og_img = f"{clean_base}/en/assets/branding/og_card_1200x630.png" if clean_base else "en/assets/branding/og_card_1200x630.png"
    hreflangs = render_hreflang_links(base_url, page_kind="index")
    ads_head = render_ads_head_tags(ads_cfg)

    route_map_js = json.dumps(
        {code: f"{locales[code].route_dir}/" for code in locale_order},
        ensure_ascii=False,
    )

    cards: list[str] = []
    for code in locale_order:
        loc = locales[code]
        cards.append(
            f'<a class="portal-lang-card" href="{html.escape(loc.route_dir)}/index.html" data-locale="{html.escape(code)}">'
            f'<span class="portal-lang-code">{html.escape(loc.iso_short)}</span>'
            f'<strong class="portal-lang-name">{html.escape(loc.native_label)}</strong>'
            f'<span class="portal-lang-tag">{html.escape(loc.site_tagline)}</span>'
            f"</a>"
        )

    return f"""<!DOCTYPE html>
<html lang="en" data-type="product">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>SlopWowToon — Original Six-Panel Fantasy MMO Comics</title>
  <meta name="description" content="Original six-panel fantasy MMO comedy strips starring nine chibi adventurers in English, Deutsch, Français, Español, 繁體中文, and 한국어.">
  <meta property="og:site_name" content="SlopWowToon">
  <meta property="og:type" content="website">
  <meta property="og:title" content="SlopWowToon — Original Six-Panel Fantasy MMO Comics">
  <meta property="og:description" content="Read {episode_count} original six-panel chibi MMO comedy strips free in six languages.">
  <meta property="og:url" content="{html.escape(canonical_url)}">
  <meta property="og:image" content="{html.escape(og_img)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:site" content="@slopwowtoon">
  <meta name="twitter:title" content="SlopWowToon">
  <meta name="twitter:description" content="Original six-panel fantasy MMO comedy strips in 6 languages.">
  <meta name="twitter:image" content="{html.escape(og_img)}">
  <link rel="canonical" href="{html.escape(canonical_url)}">
{hreflangs}
  <meta name="theme-color" content="#ffffff">
  <link rel="icon" href="assets/favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="en/assets/en_style.css{en_css_qs}">
{ads_head}
  <script>
  (function () {{
    if (window.location.search.indexOf("lang=choose") !== -1) return;
    var map = {route_map_js};
    var isFile = window.location.protocol === "file:";
    function go(code) {{
      var dir = map[code] || "en/";
      window.location.replace(isFile ? dir + "index.html" : dir);
    }}
    try {{
      var saved = (window.localStorage.getItem("slopwow_pref_lang_v1") || "").toLowerCase();
      if (saved === "ko_reddit") saved = "ko";
      if (map[saved]) {{ go(saved); return; }}
      var langs = navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || "en"];
      for (var i = 0; i < langs.length; i++) {{
        var base = String(langs[i] || "").toLowerCase().split("-")[0];
        if (map[base]) {{ go(base); return; }}
      }}
    }} catch (e) {{}}
    go("en");
  }})();
  </script>
  <style>
    .portal-shell {{ max-width: 960px; margin: 0 auto; padding: 64px 20px 80px; }}
    .portal-kicker {{ margin: 0 0 10px; font-family: var(--font-mono, monospace); font-size: 12px; letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted, #5c5f66); }}
    .portal-h1 {{ margin: 0 0 12px; font-size: clamp(34px, 5vw, 52px); letter-spacing: -0.03em; line-height: 1.05; }}
    .portal-sub {{ margin: 0 0 32px; font-size: 16px; color: var(--muted, #5c5f66); max-width: 560px; line-height: 1.6; }}
    .portal-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(250px, 100%), 1fr)); gap: 14px; }}
    .portal-lang-card {{ display: flex; flex-direction: column; gap: 6px; padding: 20px 22px; border: 1.5px solid var(--ink, #141414); border-radius: 4px; background: #fff; color: var(--ink, #141414); text-decoration: none; transition: background-color 0.15s ease, transform 0.15s ease; }}
    .portal-lang-card:hover {{ background: var(--surface, #f5f5f3); transform: translateY(-2px); }}
    .portal-lang-code {{ font-family: var(--font-mono, monospace); font-size: 12px; font-weight: 600; color: var(--accent, #1a4be0); }}
    .portal-lang-name {{ font-size: 19px; font-weight: 600; }}
    .portal-lang-tag {{ font-size: 13px; color: var(--muted, #5c5f66); line-height: 1.5; }}
    .portal-foot {{ margin-top: 40px; padding-top: 20px; border-top: 1px solid var(--border, #e5e5e2); display: flex; flex-wrap: wrap; gap: 18px; font-size: 14px; color: var(--muted, #5c5f66); }}
    .portal-foot a {{ color: var(--ink, #141414); text-decoration: underline; text-underline-offset: 3px; }}
  </style>
</head>
<body data-page="portal">
  <main class="portal-shell">
    <p class="portal-kicker">{episode_count} strips · 6 languages · @slopwowtoon</p>
    <h1 class="portal-h1">SlopWowToon</h1>
    <p class="portal-sub">Original six-panel fantasy MMO comedy strips starring nine chibi adventurers. Choose your language edition below.</p>
    <nav class="portal-grid" aria-label="Language editions">
      {''.join(cards)}
    </nav>
    <footer class="portal-foot">
      <a href="en/about.html">About</a>
      <a href="en/privacy.html">Privacy</a>
      <a href="https://x.com/slopwowtoon" target="_blank" rel="noopener noreferrer">X (@slopwowtoon)</a>
    </footer>
  </main>
</body>
</html>
"""
