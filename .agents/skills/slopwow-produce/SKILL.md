---
name: slopwow-produce
description: >-
  SlopWowToon 글로벌 6개국(EN/DE/FR/ES/ZH/KO) 와우 포에버 SD 4~7컷 웹툰을
  새 채팅에서 0원(기본 내장 image-generator 단일 통일)으로 처음부터 끝까지
  제작·검수·테스트·배포하는 만화 제작 전용 표준 런북.
  (X 홍보는 독립 프로젝트 ../sloptoon-x 전담)
  "슬롭툰 만들어줘", "신규 에피소드 제작", "글로벌 6개국 추가",
  "slopwow-produce" 요청 시 사용한다.
---

# SlopWowToon 6개국 만화 제작 전용 런북 (`slopwow-produce`)

> 전역 정책·캐스트 외형·4대 안전선 정본은 루트 [`AGENTS.md`](../../../AGENTS.md)를 따릅니다.
> 이 스킬은 새 채팅에서 **`cli scout-global` → `cli prep-cuts` → 내장 `image-generator` → `cli publish-global` → `pytest` → `deploy-pages.ps1`** 만화 제작·웹 배포 완주에만 집중합니다.
> **X(`@slopwowtoon`) 홍보는 형제 프로젝트 [`../sloptoon-x`](../../../../sloptoon-x/AGENTS.md)의 별도 채팅(`slopwow-x-promo` 스킬)에서 독립 실행합니다.**

---

## 절대 안전선 (위반 시 즉시 중단)

1. **유료 API 0원 잠금**: `SLOPTOON_ALLOW_PAID_API=1` 명시 승인 전에는 `artist.py`/`writer.py` 유료 Gemini API를 절대 호출하지 않습니다. 원화는 **기본 내장 `image-generator` 서브에이전트(`Generate ONCE only`, Dual-Master 3-Ref 락)**로 생성해 2~2.5등신 SD 화풍·캐스트 외형 정본(예: 언데드 성기사 은발 단발)을 100% 일관 유지합니다(`--engine flow`는 사용자 명시 요청 시에만 보조 사용).
2. **6개국 완전 동기화 락**: 신규 화는 반드시 `cli publish-global`로 `en`·`de`·`fr`·`es`·`zh`·`ko` 6개국 전체에 **동일 `episode_number`·동일 `story_key`·동일 순서**로 원자적 배포합니다. 글로벌 화에 `cli compose`나 `cli generate`를 사용하지 않습니다.
3. **해외 신규 소재 전용 락 (`#43+`)**: 기존 한국 포에버갤 재이식(`--from-kr`, `data/episodes/epXXX`, `kr_ep...`)은 코드 차원에서 영구 차단되었습니다. 모든 신규 에피소드는 `cli scout-global --fresh-only`로 발굴한 **해외 포럼(EN/DE/FR/ES/TW)·대만 PTT WOW의 `[FRESH]` 완전 신규 썰**만 사용하며, 기존 연재작(`#01`~`#N`)과 겹치지 않는 주제를 고르고 `bundle.json`의 `source_post_no`에 정본 `source_id`(예: `blizz_eu_de:341000`, `ptt_wow_zh:M...`)를 반드시 기록합니다.
4. **금지 콘텐츠**: 미출시 하드코어(`hardcore`/`wowhardcore`/`하드코어`/`專家模式`), 한국판(`/ko/`) `역수출`·`레딧`, URL 내 `reddit`, 비한국어 툴팁의 `wowhead_item_id`·한글·스크린샷 경로, 공개 페이지 `r/...`·닉네임·길드명, `@slopwowtoon` 외 서브 X 핸들을 금지합니다.
5. **외부 게시 금지**: 이 프로젝트(`sloptoon`)는 자체 정적 아카이브(`slopwow.github.io`) 빌드·배포만 수행하며, X 업로드나 디시인사이드 등 외부 커뮤니티 게시를 수행하지 않습니다.

---

## 표준 6단계 절차

### 1. 해외 신규 소재 선정 (`[FRESH]` 전용)
- 아래 명령으로 이미 제작된 스레드(포맷 무관 자동 정규화)와 기존 연재작 중복 주제를 제외하고 해외 포럼·PTT WOW 신규 후보를 정찰합니다.
  ```powershell
  python -m wow_sloptoon.cli scout-global --fresh-only --limit 15
  ```
  - 출력된 `[FRESH]` 후보 중 미출시 하드코어·**언어 장벽/지역 서버 언어 갈등/특정 언어 말장난(6개국 보편 공감 불가)**·밸런스/너프 징징·토큰/결제·스트리머 분쟁이 아닌 **어느 나라 유저든 10초 안에 웃는 보편 와우 체험담/인간극 썰** 1편을 고르고, 원글 URL 본문·댓글을 직접 읽어 팩트를 확인합니다.
  - **필수**: 선택한 글의 정본 `id=` 값(예: `ptt_wow_zh:M.1795135552.A.E95`, `blizz_eu_de:339511`)을 `bundle.json`의 `source_post_no`에 그대로 기입합니다(중복 제작 영구 방지).
  - 사용자가 직접 해외 스레드 URL이나 오리지널 주제를 지정했다면 해당 소재를 사용하되, 기존 `#01`~`#N` 주제와 겹치지 않도록 확인합니다.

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
- **1단계 (`cut_01` 앵커 준비)**:
  ```powershell
  python -m wow_sloptoon.cli prep-cuts data/raw_cuts/<story_key>/bundle.json
  ```
  - 기본값(`--engine builtin`)으로 실행하면 ① 구 한국 포에버갤 재이식·기제작 스레드 차단 ② 기존 아카이브 주제 중복 경고(`[TOPIC OVERLAP WARN]`) ③ 6개국 대본 감사 통과 후 `data/raw_cuts/enNNN/`에 Dual-Master 3-Ref **내장 `image-generator` 브리프(`cut_01_brief.txt`)**가 생성됩니다(임의 캐스트 설명 하드코딩 금지 — 반드시 `cli prep-cuts` 산출 브리프 사용).
  - **기본 엔진 — 내장 `image-generator` 서브에이전트 (0원, 2~2.5등신 SD 일관성 최우선)**:
    1. `cut_01_brief.txt` 전문을 그대로 `image-generator` 서브에이전트에 전달해 1회 생성합니다(`Generate ONCE only`).
    2. 생성된 이미지를 `data/raw_cuts/enNNN/cut_01.png`로 복사합니다.
  - **1단계 검수 기준**: `read_file`로 `cut_01.png`를 직접 확인(2~2.5등신 SD, 말풍선 여백 확보, 무텍스트, `assets/turnarounds/` 캐스트 외형·머리색 100% 일치 — 특히 언데드 성기사는 은발 단발). **캐릭터 주변의 귀여운 만화 이펙트(방구 뿡뿡/장난기 연기, 땀방울, 반짝임, 집중선 등)는 적극 허용하며 과도한 순백 집착으로 재생성하지 않습니다**(패널 전체가 어둡게 덮이거나 테두리·외형 이탈이 생긴 경우만 재생성).

### 4. 2단계 (`cut_02..N` 생성 & 화자 좌우 실물 보정)
```powershell
python -m wow_sloptoon.cli prep-cuts data/raw_cuts/<story_key>/bundle.json --anchor data/raw_cuts/enNNN/cut_01.png
```
- **기본 엔진 (내장 `image-generator`)**:
  - 생성된 `cut_02_brief.txt`~`cut_0N_brief.txt`를 **최대 3컷씩 병렬 배치**로 `image-generator`에 전달합니다(`Generate ONCE only`).
  - 완료된 이미지를 `data/raw_cuts/enNNN/cut_02..0N.png`로 복사합니다.
- **선택 보조 엔진 (`--engine flow` — 사용자 명시 요청 시에만)**:
  - 사용자가 Google Flow를 명시 요청한 경우에만 `cli prep-cuts ... --engine flow`로 `flow_refs/`와 `cut_XX_flow_prompt.txt`를 생성해 사용합니다.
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
slopwow-produce 스킬을 사용해 SlopWowToon 글로벌 6개국(EN/DE/FR/ES/ZH/KO) 신규 에피소드 1편을 처음부터 끝까지 0원 파이프라인(내장 image-generator 단일 통일)으로 제작·검수·테스트·배포(slopwow.github.io)까지 완료해줘. (X 홍보는 별도 sloptoon-x 프로젝트에서 진행하므로 생략)
말투 원칙: references/slang_bible.md를 참고해 각국 와우 커뮤니티 실제 말투·줄임말·은어·파티창 구어체를 적극 사용하고, 어색한 번역투·정중한 교과서체는 배제할 것.
소재: scout-global --fresh-only로 해외 포럼·PTT에서 기존 연재작과 주제가 안 겹치는 완전 신규 와우 포에버 갓스토리 자동 엄선 (직접 지정 시 여기에 해외 스레드 URL 또는 주제 입력)
```
