# 와우 포에버 슬롭툰 (`sloptoon`) — Cross-AI Project Instructions (SSOT)

이 문서는 `slopwow/slopwow.github.io` 공개 저장소의 **단일 정본(SSOT) 지시서**입니다. 모든 AI 에이전트는 이 문서를 기준으로 작업합니다.

> **운영 모드**: 디시인사이드 업로드는 영구 중단(자동 게시 금지·미게시) 상태이며, 자체 정적 웹 아카이브([slopwow.github.io](https://slopwow.github.io/)) 전용으로 제작·배포합니다.

## 1. 글로벌 멀티문화 대전략 · 원조 슬롭툰 서사 구조 · 익명성 규칙
- **글로벌 6개 문화권 대장 사이트(`SlopWowToon`) & 와우 포에버 보편 갓스토리 엄선 (`global_scout.py`, `global_culture.py`)** – 6개국 동시 연재 사이트([slopwow.github.io](https://slopwow.github.io/): 루트 `/` 언어 자동 라우팅 포털 + `/en/`, `/de/`, `/fr/`, `/es/`, `/zh/`, `/ko/`)가 프로젝트의 **단일 간판(대장) 사이트**이며, 기존 디시 포에버갤 파쿠리 웹페이지(`/` 구버전)와 `/reddit/` URL은 영구 폐쇄했습니다. **6대 문화권 와우 포에버 커뮤니티**(`EN` US/EU 포럼·Reddit, `DE` EU-DE 포럼, `FR` EU-FR 포럼, `ES` EU-ES/LATAM 포럼, `ZH` 繁體中文 PTT WOW·TW 포럼, `KO` 한국어 커뮤니티)에서 **어느 문화권 유저가 봐도 바로 빵 터지는 와우 포에버(Classic+) 보편 인간극 갓스토리**만 엄선합니다(`cli scout-global`, **미출시 하드코어 모드(`hardcore`/`하드코어`/`專家模式`)·밸런스 징징·패치노트·결제/정지·구인글·스트리머/개발진 분쟁 자동 컷**).
  - 원화 1회 제작 → 6개 언어(`en`, `de`, `fr`, `es`, `zh`, `ko`) **직역 금지·현지 와우 커뮤니티 실제 말투·은어·줄임말 초월 각색(Transcreation)**으로 동시 조판합니다. 전 6개국은 **동일 편수·동일 순서·동일 `episode_number`(`#01`~`#N`)·동일 `story_key`**를 영구 강제하며(`cli prep-cuts` + `cli publish-global` 원자적 실행), 브랜드·히어로 타이틀은 전 언어 **`SlopWowToon`** 단일 고정·X 링크는 **`@slopwowtoon`** 단일 계정을 사용합니다(한국어판 UI/대본에 `역수출`·`레딧` 금지, URL 내 `reddit` 영구 금지, 비한국어 툴팁 `wowhead_item_id=None`·한글 0글자, 공개 페이지 `r/...` 노출 금지; `audit_global_script` 통과 필수).
  - **광고 준비 & X(`@slopwowtoon`) 홍보 본진 3대 기둥 (`x_social.py`, `reaction_pack.py`)**: 모든 6개국 페이지에 `about.html`·`privacy.html`·에피소드 텍스트 노트·설정형 광고 슬롯(`data/ads_config.json`, `ads.txt` 자동 출력)을 내장합니다. X(`@slopwowtoon`)는 만화 도배 대신 3대 기둥으로 운영합니다: ① **메인(바이럴 답글 짤 투척)**: 대형 와우 트윗 답글에 **텍스트 0글자(`text=""`)·무워터마크 짤방 1장**만 투척(짤 안의 문구가 전부, `data/x_kit/reply_memes/` 28종 + `cli x-social reply-meme`) ② **무워터마크 디코 리액션 스티커 드롭**: `reaction_pack.py` 20종(워터마크 0%) 4장 드롭 + 본문 무링크·무해시태그 + 셀프 답글(`Link-in-Reply`)로 `stickers.html` 연결 ③ **팬덤·신규 화 1장 짤**: 9인 캐스트·펫 2종 팬덤 카드(`fandom_pet_battle`, `fandom_caption_*`, `fandom_cast_grid`) 및 짤방감이 뛰어난 화만 내장 `image-generator` 1장 홍보 짤 선별 업로드(Google Flow 등 외부 생성기 금지, `data/x_kit/published_x.json` 기록; 로그인·CAPTCHA 팝업 시 우회 금지·즉시 중단).
  - **새 채팅 표준 제작 런북**: 글로벌 6개국 신규 제작 또는 로컬 보존 `data/episodes/epXXX` 이식은 워크스페이스 스킬 [`.agents/skills/slopwow-produce/SKILL.md`](./.agents/skills/slopwow-produce/SKILL.md)를 따라 실행합니다.
- **원글 미독자 100% 이해 · 원조 슬롭툰 이야기 구성형식 (최우선 원칙)** – 원글을 **전혀 읽지 않은 독자**가 만화만 봐도 10초 안에 상황·반전·웃음을 100% 이해해야 합니다.
  - **원조 슬롭툰 5비트 수미상관(Boomerang) 구조**: ① **가벼운 도입·허세(Casual Hook)** → ② **황당 발단 & 시각 은유(Visual Metaphor — 말로 설명하지 말고 물리적·직관적 개그 장면으로 치환)** → ③ **톤 급반전(Tonal Whiplash — 정색/배신/현타)** → ④ **무언 대왕 클로즈업 정지 컷(`wordless=True`, 1초 침묵 타격)** → ⑤ **1컷과 맞물리는 부메랑 펀치라인 & 쿨데드팬 한마디**.
  - **성격 충돌 & 설명 박스 분리**: 열혈/허당 주연과 쿨데드팬 직언 캐릭터가 부딪히는 1~2줄 찰진 파티창 구어체(1말풍선 1화자, 벽돌·AI 해설체·애교 복붙·욕설·현대어 `119` 등 금지)를 유지하고, 생소한 아이템·스킬·규칙은 대사 대신 원조 슬롭툰 설명 박스처럼 모서리 `item_tooltip` 카드로 깔끔히 분리합니다.
  - **원글 팩트 충실·분량**: **4~7컷(권장 5~6컷, 2단 단독컷)** 완결, **V4 5막(10~14컷) 영구 폐기**.
- **100% 익명화** – 실명·닉네임·`u/...`·길드명·서버 저격·커뮤니티 메타(`r/...`, `개념글 갔네`)는 어디에도 남기지 않고 직업 호칭으로만 표기합니다. 한국 포에버관(`wowforever`) `source_title`은 원문 제목 100% 일치 유지.

## 2. 비주얼 정본 — 노선 A 2~2.5등신 SD & 핵심만 지시하는 슬림 프롬프팅
- **2~2.5등신 동글동글 말랑 귀염뽀짝 SD 단일 마스터** – 모든 작화의 화풍·비율·선화·채색·표정 감성은 듀얼 스타일 마스터 `assets/style_master_ep077.jpg` + `assets/style_master_ep025.jpg`(legacy fallback: `assets/diorama_style_ref.jpg`, 레퍼런스 인물 복사 금지)와 9인 2.5등신 3면 턴어라운드 정본 `assets/turnarounds/<cast_id>.jpg`(fallback `assets/cast_sheet_c.jpg`)만을 기준으로 삼습니다.
  - **말풍선 없이도 바로 읽히는 컷 & 샷 스케일 변주**: 얇은 잉크 펜선, 산뜻한 2단 셀 채색, 동글동글 2~2.5등신 SD 비율, 과장된 개그 표정, **모든 몹·보스·NPC·탈것·동물 SD 통일**을 유지합니다. **매 컷 전신 정면 복사 금지** — 원경 시각 은유, 바스트업, OTS, 로우/하이앵글, 뒷모습 등 장면 비트에 맞는 샷 스케일을 자유롭게 섞어 눈으로 먼저 웃게 만듭니다.
  - **듀얼 마스터 2단계 3-Ref 화풍 락 & 슬림 핵심 프롬프팅 (`artist.build_builtin_cut_brief`)**:
    - 과도한 규칙·금지어·의상 체크리스트·전신 % 강제 도배는 창작과 연기를 경직시키므로 **레퍼런스 3장에 화풍·의상을 맡기고 프롬프트는 장면 행동·표정·시각 은유·핵심 소품 위주로 슬림하게 지시**합니다(`flat`/`stiff` 및 눈·피부색 변질 수식어만 회피, 트리거된 소품 주의사항만 최소 첨부).
    - **듀얼 스타일 마스터 정본**: ① **Ref 1 = `assets/style_master_ep077.jpg`**(화풍·선화·2단 셀·점코 고정, 인물 복사 금지), ② **Ref 2 = `ref_composer.build_cut_cast_ref_sheet()` 캐스트·펫 정면 콤보 보드 1장**(`data/raw_cuts/_new_refs/ref2/` 배치, 의상만 참고하고 포즈는 매 컷 새로 연기), ③ **Ref 3 = 1단계 `cut_01`은 `assets/style_master_ep025.jpg`**(순백 여백·비율 앵커), **2단계 `cut_02~07`은 확정된 같은 화 `cut_01` 앵커**.
    - **운영 리듬**: `cut_01` 앵커 확정 후 `cut_02~07`을 **3컷 내외 병렬 배치**(단발 생성 `Generate ONCE only`)로 돌리고, 조판 완료 화마다 시각 검수(미세 픽셀 잡티 0원 정리, 구도·외형 이탈 컷만 부분 재생성)를 병행합니다.
  - **영구 폐기**: **3~3.5등신·3.5~4등신 마네킹 비율, V4 5막 멀티패널, 흑마법사의 빨간 임프 인형 중복 소지는 영구 폐기**합니다.
- **9인 캐스트 핵심 외형 정본 & 고정 동행 펫 2종 (`src/wow_sloptoon/cast.py`)** – 9명 모두 밝고 깨끗한 피부(`fair-skinned`), 호드 4인은 귀여운 괴물 후드/해골 모자 유지: **오크 전사**(초록 코·양옆 귀·뿔·후드 어금니가 온전한 초록 오크 후드·검은 앞머리 & 포니테일·초록 소매·방패 뒤 착용·꼬리 0), **드워프 사냥꾼**(매끈한 민턱·수염 0·주황 앞머리 + 양옆 땋은 양갈래 2줄), **노움 도적**(금발 앞머리·분홍/파랑 투톤 양갈래·머리핀 0), **나이트엘프 사제**(연보라 반묶음·생기 있는 연보라/은빛 큰 SD 눈·보라 사제복·허리 미니 성서 & 황금 묵주·황금 십자 지팡이·천사링/날개 0), **스카이본 마법사**(하늘색 하이 사이드포니·밝은 시안 별동공 눈·구름/날개 뱃지 파란 마법사 모자·구름 망토·허리 미니 변이 양 참·파란 수정구 지팡이·세일러복 0), **트롤 주술사**(하늘색 후드·어두운 후드 눈 2개·빨간 모히칸·민트 단발·긴팔 하늘색 후디·허리 미니 토템·꼬리 0), **인간 흑마법사**(보라 후드·검은 양갈래 보라 하이라이트·마법서/영혼석·빨간 임프 0).
  - **고정 동행 펫 2종 (동글동글 초귀염 마스코트)**: `드워프 사냥꾼` 등장 시 **아기 곰**(`assets/turnarounds/hunter_bear.jpg` — 동글동글 갈색 아기 곰 + 크림 주둥이·크림 배 + 초록 스카프), `인간 흑마법사` 등장 시 **공허방랑자**(`assets/turnarounds/warlock_voidwalker.jpg` — 동글동글 말랑 보라 공허방랑자 + 별빛 배 + 황금 팔찌 + 황금 눈만·입/다리 0)가 주인 곁에서 함께 리액션합니다(컷당 1~2명 주연 제한 미산입).
- **깔끔한 순백 `#FFFFFF` 중심 컷 연출 & 조판** – 기본 컷은 **100% 순백 `#FFFFFF` 여백 배경** 위에 2~2.5등신 SD 캐릭터를 시원한 크기로 배치하고 장면에 꼭 필요한 최소 소품·발밑 바닥 터치만 추가합니다(사각형 배경 블록·회색 그라데이션·패널 테두리 금지, 컷당 1~2명 집중, 무언 대왕 클로즈업 정지 컷 최소 1컷, Clean Hand 무기 수납, `src/wow_sloptoon/wow_lore.py` Classic+ 고증 준수).
- **말풍선·툴팁·워터마크** – 4배 슈퍼샘플링 타원 말풍선(`overlap_px == 0`), 핵심 아이템 및 생소한 직업 특성·스킬(예: 포에버 신규 특성 `고독한 늑대`) 컷의 와우 툴팁 카드(`src/wow_sloptoon/item_tooltip.py`, 화자 반대 모서리 배치·`tooltip_overlap_px == 0`), 통합본(`episode_full.jpg`) 최하단 `slopwow.github.io` 900×132 순백 유인 배너를 유지합니다.

## 3. 작화·대본 비용 안전선(유료 API 기본 잠금) · 명령 · 배포
- **유료 `GEMINI_API_KEY` 무단 호출 영구 금지 (절대 규칙)** – 환경변수에 `GEMINI_API_KEY`가 있더라도 **사용자 사전 명시 승인 없이 `artist.py`/`writer.py` 유료 Gemini API(`gemini-nano-banana-2.1`, `gemini-4-hydrogen`)를 절대 호출하지 않습니다.** 코드 차원에서 `SLOPTOON_ALLOW_PAID_API=1` 미설정 시 유료 API 호출이 자동 차단(Hard Lock)됩니다.
  - **기본 0원 제작 파이프라인**: ① 대본 `script.json`은 에이전트가 직접 작성(구독 토큰, API 0원) → ② 원화 `data/raw_cuts/epXXX/cut_*.png`는 **Antigravity 내장 `image-generator` 서브에이전트**(구독 내장 쿼터, 추가 과금 0원)로 생성 → ③ 조판·사이트 빌드(`cli compose`, `cli build-site`)는 100% 로컬 Python/PIL 실행(0원).
  - **유료 API 명시 승인 시 표준** – 사용자가 유료 API 사용을 명시 승인한 경우에만 `SLOPTOON_ALLOW_PAID_API=1`과 `google-genai >= 3.2.0` Interactions API(`gemini-4-hydrogen`, `gemini-nano-banana-2.1`)를 사용합니다(구형 SDK 및 `gemini-2.5-*` 금지).
- **공개 웹 클린 원칙** – 원격 배포는 `slopwow/slopwow.github.io`(`main`: 소스, `gh-pages`: 정적 사이트)입니다. `site/`에 업로드 도우미, 외부 글쓰기 링크, 관리/디버그 UI를 절대 노출하지 않습니다.
- **필수 실행·검증·배포 명령**
```powershell
python -m pytest -v                                                              # 단위·통합·6개국 동기화 테스트 실행
python -m wow_sloptoon.cli scout-global --limit 15                               # 글로벌 6대 문화권 와우 포에버 소재 정찰(중복 자동 제외)
python -m wow_sloptoon.cli prep-cuts <bundle.json> [--anchor cut_01.png | --from-kr epXXX]  # 6개국 대본 감사 + 3-Ref 브리프/클린컷 준비
python -m wow_sloptoon.cli publish-global <bundle.json> --raw-dir <dir>          # 6개국 동일 #N 원자적 조판 + @slopwowtoon X킷 + site/ 빌드
python -m wow_sloptoon.cli publish-x --episode enNNN [--promo-image <img.jpg> | --promo-cut <cut.png> --caption "<영문 밈>"] [--render-only | --backend auto] # 선별된 화만 내장 화풍 1장 X 홍보 짤 게시
python -m wow_sloptoon.cli x-social build                                        # 무워터마크 답글 짤 28종·디코 스티커 드롭·팬덤 카드 일괄 빌드
python -m wow_sloptoon.cli x-social reply-meme --base who_pulled --caption "TEXT" --json # 텍스트 0글자·무워터마크 바이럴 답글 짤 즉시 생성
python -m wow_sloptoon.cli build-site                                            # site/ 6개국 대장 정적 웹 아카이브 빌드
powershell -ExecutionPolicy Bypass -File .\deploy-pages.ps1                      # main & gh-pages 원클릭 배포 (운영: .\run-factory.ps1)
```

## 4. 크로스-AI 협업·실물 검증·4대 안전선
- **소통 형식** – 한국어 존댓말, **설명 → `### 결론` → `### 다음 확인 사항`(2개)** 구조, 1단락 1–2문장, 클릭 가능한 파일/URL 링크, 직설적 Go/Pivot/Kill 판정을 유지합니다.
- **실물 E2E 검증 필수** – Exit Code 0만으로 완료 보고하지 않고 `python -m pytest -v` 통과, 실제 렌더링 이미지의 2~2.5등신 SD 화풍·서사 이해도·말풍선/툴팁 무겹침(`0px`), 라이브 URL HTTP 200 및 콘솔 0에러를 직접 확인합니다.
- **4대 안전선** – ① 공개 웹(`site/`) 업로드·관리·디버그 UI 및 PUBLIC PII(개인 실명·소속·거주지·로컬 절대경로)·비밀정보(`.env*` 등) 0바이트 ② 100% 익명화 ③ 소유 저장소 배포 자율 vs 디시인사이드 등 외부 커뮤니티 신규 게시 영구 중단(CAPTCHA 우회 영구 금지) ④ 유료 과금 확대·계정 약관 리스크 사전 승인.
