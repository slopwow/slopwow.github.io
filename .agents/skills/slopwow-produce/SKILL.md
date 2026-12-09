---
name: slopwow-produce
description: >-
  SlopWowToon 글로벌 6개국(EN/DE/FR/ES/ZH/KO) 와우 포에버 SD 4~7컷 웹툰을
  새 채팅에서 0원(기본 Google Flow Nano Banana 3 2K + 내장 image-generator 폴백 유지)으로
  처음부터 끝까지 제작·검수·테스트·배포하는 만화 제작 전용 표준 런북.
  (X 홍보는 독립 프로젝트 ../sloptoon-x 전담)
  "슬롭툰 만들어줘", "신규 에피소드 제작", "글로벌 6개국 추가", "한국 에피 글로벌 이식",
  "slopwow-produce" 요청 시 사용한다.
---

# SlopWowToon 6개국 만화 제작 전용 런북 (`slopwow-produce`)

> 전역 정책·캐스트 외형·4대 안전선 정본은 루트 [`AGENTS.md`](../../../AGENTS.md)를 따릅니다.
> 이 스킬은 새 채팅에서 **`cli scout-global` → `cli prep-cuts` → `Google Flow Nano Banana 3` (폴백: 내장 `image-generator`) → `cli publish-global` → `pytest` → `deploy-pages.ps1`** 만화 제작·웹 배포 완주에만 집중합니다.
> **X(`@slopwowtoon`) 홍보는 형제 프로젝트 [`../sloptoon-x`](../../../../sloptoon-x/AGENTS.md)의 별도 채팅(`slopwow-x-promo` 스킬)에서 독립 실행합니다.**

---

## 절대 안전선 (위반 시 즉시 중단)

1. **유료 API 0원 잠금**: `SLOPTOON_ALLOW_PAID_API=1` 명시 승인 전에는 `artist.py`/`writer.py` 유료 Gemini API를 절대 호출하지 않습니다. 원화는 **기본 Google Flow(`flow.google.com`) Nano Banana 3 (`2K`, `사고 수준: 높음`, `0 크레딧`)**로 생성하며, **내장 `image-generator` 서브에이전트(`1K`, `Generate ONCE only`)**는 폴백·빠른 초안·비교용 보조 엔진으로 상시 유지합니다.
2. **6개국 완전 동기화 락**: 신규 화는 반드시 `cli publish-global`로 `en`·`de`·`fr`·`es`·`zh`·`ko` 6개국 전체에 **동일 `episode_number`·동일 `story_key`·동일 순서**로 원자적 배포합니다. 글로벌 화에 `cli compose`나 `cli generate`를 사용하지 않습니다.
3. **금지 콘텐츠**: 미출시 하드코어(`hardcore`/`wowhardcore`/`하드코어`/`專家模式`), 한국판(`/ko/`) `역수출`·`레딧`, URL 내 `reddit`, 비한국어 툴팁의 `wowhead_item_id`·한글·스크린샷 경로, 공개 페이지 `r/...`·닉네임·길드명, `@slopwowtoon` 외 서브 X 핸들을 금지합니다.
4. **외부 게시 금지**: 이 프로젝트(`sloptoon`)는 자체 정적 아카이브(`slopwow.github.io`) 빌드·배포만 수행하며, X 업로드나 디시인사이드 등 외부 커뮤니티 게시를 수행하지 않습니다.

---

## 경로 선택

- **경로 A (신규 오리지널 6개국 제작)**: 해외/국내 와우 포에버 커뮤니티 소재로 원화를 새로 그려 `#N` 6개국 동시 출시.
- **경로 B (기존 한국 `/` 에피소드 6개국 이식)**: `data/episodes/epXXX/`의 현대 2~2.5등신 SD 원화(`total_overlap_px == 0`)에서 말풍선을 무손실 제거해 원화 재생성 없이 6개국 동시 출시.

---

## 표준 6단계 절차

### 1. 소재 선정
- **경로 A**: 아래 명령으로 이미 제작된 소재를 자동 제외하고 후보를 정찰합니다.
  ```powershell
  python -m wow_sloptoon.cli scout-global --limit 15
  ```
  - 미출시 하드코어·밸런스 징징·패치노트·구인글을 제외하고, 원글을 안 읽어도 10초 안에 빵 터지는 **와우 포에버 보편 인간극 갓스토리** 1편을 고릅니다.
  - 사용자가 직접 주제·URL·한국 에피소드 번호를 지정했다면 해당 소재를 사용합니다.
- **경로 B**: 이식할 `data/episodes/epXXX/script.json`과 `audit.json`(`total_overlap_px == 0`, `total_tooltip_overlap_px == 0`)을 읽고, 구화풍이면 이식 대신 경로 A로 리드로우합니다.

### 2. `GlobalEpisodeBundle` JSON 작성 (6개국 현지 커뮤니티 은어 초월 각색)
- **필수 선행 조회**: 대사를 쓰기 전에 반드시 [**6개국 와우 커뮤니티 은어·줄임말 바이블 (`references/slang_bible.md`)**](./references/slang_bible.md)을 읽고 각국 실제 서버 줄임말·은어·파티창 반말 구어체를 적용합니다.
  - **정중한 교과서체·번역투 전면 금지**: 독일어 `Sie` (`du` + `DD/Inze/porten/Angstblase`), 프랑스어 단수 `vous` (`tu` + `pex/DJ/PU/cupi/stuff/TP`), 스페인어 `usted` (`tú` + `mazmo/pullear/pompa/manco`), 중문 과잉 문어체(표준 번체 + `打本/野團/OT/拉人/放生`), 한국어 AI 해설체(`~하였습니다`, `~하는 상황`)를 금지합니다.
  - 해외 포럼(`scout-global`) 소재라면 원글·댓글 속 실제 현지 표현까지 적극 흡수합니다.
- 작업 파일 경로: `data/raw_cuts/<story_key>/bundle.json` (`.gitignore` 대상, 레포 미오염).
- 구조 샘플은 [references/bundle_example.json](./references/bundle_example.json)을 따릅니다.
- **서사 규칙**:
  - **원조 슬롭툰 5비트 수미상관(Boomerang)**: ① 가벼운 허세 도입 → ② 황당 발단·시각 은유 → ③ 톤 급반전 → ④ 무언 대왕 클로즈업(`wordless: true`, 최소 1컷) → ⑤ 1컷과 맞물리는 부메랑 펀치라인.
  - **4~7컷(권장 6컷, 1·3·5번 `4:3`/`top`, 2·4·6번 `16:9`/`bottom`)**, 1말풍선 1화자, 1~2줄 현지 파티창 구어체(직역 금지 — EN/DE/FR/ES/ZH-TW/KR 현지 와우 용어 초월 각색).
  - **툴팁 규칙**: 생소한 아이템·스킬·포에버 특성만 `tooltips`에 추가하되, 비한국어 5개국(`en`/`de`/`fr`/`es`/`zh`)은 반드시 `wowhead_item_id: null`, `image_path: null`, 해당 언어 텍스트로 작성합니다.
  - **`episode_number` 생략**: `null`로 두면 `publish-global`이 6개국 공통 다음 번호(`max + 1`)를 자동 할당합니다.

### 3. 사전 감사 & 컷 준비 (`cli prep-cuts`) + Stage 1 (`cut_01` 앵커)
- **경로 B (한국 `/` 에피소드 이식)**:
  ```powershell
  python -m wow_sloptoon.cli prep-cuts data/raw_cuts/<story_key>/bundle.json --from-kr epXXX
  ```
  - 6개국 대본 감사 통과 후 `data/en/_clean_cuts/epXXX/cut_01..0N.png`를 무손실 추출합니다. 추출된 컷 1~2장을 `read_file`로 확인한 뒤 바로 **5단계**로 건너뜁니다.
- **경로 A — 1단계 (`cut_01` 앵커 준비)**:
  ```powershell
  python -m wow_sloptoon.cli prep-cuts data/raw_cuts/<story_key>/bundle.json
  ```
  - 기본값(`--engine flow`)으로 실행하면 6개국 대본 감사 통과 후 `data/raw_cuts/enNNN/`에 **Flow용** `flow_refs/` + `cut_01_flow_prompt.txt`와 **내장 폴백용** `cut_01_brief.txt`가 동시에 생성됩니다.
  - **기본 엔진 — Google Flow Nano Banana 3 (2K, 0 크레딧, 리모트 무인 완결)**:
    1. `chrome-devtools` MCP로 `https://flow.google.com/` 프로젝트 열기(기존 화 프로젝트에 `style_master_ep077`·`ep025`가 이미 올라와 있으면 재사용 가능, 아니면 새 프로젝트 생성).
    2. 생성 설정 확인: **`🍌 Nano Banana 3`** · **`2K`** · **`사고 수준: 높음`** · **`x1`** · **`4:3`(홀수 컷)** / **`16:9`(짝수 컷)** · **`생성 시 0 크레딧`**.
    3. **무인 레퍼런스 업로드**: `chrome-devtools`의 `upload_file`이 워크스페이스 경로 제한으로 거부되면, Flow에서 `"미디어 업로드"` 버튼 클릭 → **`agent-desktop` MCP**로 Windows `"열기"` 파일 다이얼로그의 `"파일 이름(N):"` 입력란에 `flow_refs/` 파일 절대경로를 넣고 `"열기(O)"`를 클릭해 무인 업로드합니다.
    4. `[Ref 1: 01_style_master_ep077.jpg, Ref 2: cut_01_ref2.jpg, Ref 3: 02_style_master_ep025.jpg]` 순서로 3칩 첨부 → `cut_01_flow_prompt.txt` 전문 붙여넣기 → 1회 생성.
    5. 생성 완료된 2K 원본 이미지(`flow.google.com/asb/...=s0`)를 다운로드 또는 열려 있는 Flow 탭의 `evaluate_script`로 가져와 `data/raw_cuts/enNNN/cut_01.png`로 저장합니다.
  - **보조/폴백 엔진 — 내장 `image-generator` (1K, 0원)**:
    - 사용자가 내장 엔진을 지정하거나 Flow 세션 만료·장애·A/B 비교가 필요할 때는 `cli prep-cuts ... --engine builtin` 및 `cut_01_brief.txt` 전문을 그대로 `image-generator` 서브에이전트에 전달해 1회 생성합니다.
  - **1단계 검수 기준**: `read_file`로 `cut_01.png`를 직접 확인(2~2.5등신 SD, 말풍선 여백 확보, 무텍스트, 캐스트 외형 일치). **캐릭터 주변의 귀여운 만화 이펙트(방구 뿡뿡/장난기 연기, 땀방울, 반짝임, 집중선 등)는 적극 허용하며 과도한 순백 집착으로 재생성하지 않습니다**(패널 전체가 어둡게 덮이거나 테두리가 생긴 경우만 재생성).

### 4. 2단계 (`cut_02..N` 생성 & 화자 좌우 실물 보정 — 경로 A 전용)
```powershell
python -m wow_sloptoon.cli prep-cuts data/raw_cuts/<story_key>/bundle.json --anchor data/raw_cuts/enNNN/cut_01.png
```
- **기본 엔진 (Google Flow Nano Banana 3)**:
  - `flow_refs/`에 자동 준비된 `03_cut_01_anchor.png`와 각 컷 `cut_02_ref2.jpg`~`cut_0N_ref2.jpg`를 `agent-desktop`으로 업로드합니다.
  - 각 컷마다 비율(`4:3`/`16:9`)을 맞추고 `[Ref 1: ep077, Ref 2: cut_XX_ref2, Ref 3: 03_cut_01_anchor]` 3칩 첨부 + `cut_XX_flow_prompt.txt` 입력으로 2K 생성합니다.
  - Chrome 다중 다운로드 스로틀을 피하기 위해 생성된 2K 원본 URL(`=s0`)을 열려 있는 Flow 탭에서 안전하게 추출해 `data/raw_cuts/enNNN/cut_02..0N.png`로 저장합니다.
- **보조/폴백 엔진 (내장 `image-generator`)**:
  - 생성된 `cut_02_brief.txt`~`cut_0N_brief.txt`를 **최대 3컷씩 병렬 배치**로 `image-generator`에 전달합니다(`Generate ONCE only`).
- 모든 컷을 `read_file`로 직접 검수하고 `data/raw_cuts/enNNN/cut_02..0N.png`로 저장합니다.
- **필수 꼬리 점검**: 각 컷 이미지에서 실제 화자가 왼쪽/중앙/오른쪽 어디에 그려졌는지 눈으로 확인하고, `bundle.json`의 `tail_target`·`bubble_side`가 실제 화자 위치와 다르면 조판 전에 바로 수정합니다.

### 5. 6개국 원자적 조판·사이트 빌드 (`cli publish-global`)
```powershell
python -m wow_sloptoon.cli publish-global data/raw_cuts/<story_key>/bundle.json --raw-dir <raw_dir>
```
- 내부에서 자동으로 수행되는 작업:
  1. 6개국 대본 재감사 + 전 6개국 동일 `#N`·`story_key` 동기화 검증.
  2. 스테이징 폴더에서 6개국 동시 조판(Q90 JPG, 말풍선·툴팁 겹침 `0px` 통과 시에만 일괄 커밋 — 중간 실패 시 0 오염).
  3. `site/` 정적 아카이브 재빌드 및 GitHub Pages 1 GB 여유 용량 출력.
- **실물 렌더링 검수**: `data/en/episodes/enNNN/page_1.jpg`, `data/zh/episodes/zhNNN/page_1.jpg`(번체 두부 `□` 0건 확인), `data/ko/episodes/koNNN/page_1.jpg`를 `read_file`로 직접 확인합니다.

### 6. 테스트·배포·라이브 실측 검증
```powershell
python -m pytest -v
powershell -ExecutionPolicy Bypass -File .\deploy-pages.ps1 -SkipBuild
gh api repos/slopwow/slopwow.github.io/pages/builds/latest --jq "{status, commit, updated_at, error}"
```
- `pytest -v` 100% 통과(6개국 편수·순서·번호·겹침 `0px`·금지어 0건·광고 준비 페이지 검증) 후 배포합니다.
- `status == "built"` 확인 뒤 `/`, `/en/`, `/de/`, `/fr/`, `/es/`, `/zh/`, `/ko/` 및 신규 `#N` 에피소드 페이지의 **HTTP 200**을 실측 검증하고 종료합니다.

---

## 새 채팅 바로 실행용 마스터 프롬프트 (만화 제작 전용 — `sloptoon` 폴더에서 열기)

```text
slopwow-produce 스킬을 사용해 SlopWowToon 글로벌 6개국(EN/DE/FR/ES/ZH/KO) 신규 에피소드 1편을 처음부터 끝까지 0원 파이프라인(기본 Google Flow Nano Banana 3 2K 무인 생성, 불가 시 내장 image-generator 폴백)으로 제작·검수·테스트·배포(slopwow.github.io)까지 완료해줘. (X 홍보는 별도 sloptoon-x 프로젝트에서 진행하므로 생략)
말투 원칙: references/slang_bible.md를 참고해 각국 와우 커뮤니티 실제 말투·줄임말·은어·파티창 구어체를 적극 사용하고, 어색한 번역투·정중한 교과서체는 배제할 것.
소재: scout-global로 와우 포에버 보편 갓스토리 자동 엄선 (직접 지정 시 여기에 주제/URL/한국 ep번호 입력)
```
