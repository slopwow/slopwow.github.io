---
name: slopwow-produce
description: >-
  SlopWowToon 글로벌 6개국(EN/DE/FR/ES/ZH/KO) 와우 포에버 SD 4~7컷 웹툰을
  새 채팅에서 0원(내장 image-generator)으로 처음부터 끝까지 제작·검수·배포·X 자동 업로드하는 표준 런북.
  "슬롭툰 만들어줘", "신규 에피소드 제작", "글로벌 6개국 추가", "한국 에피 글로벌 이식",
  "slopwow-produce" 요청 시 사용한다.
---

# SlopWowToon 6개국 동시 제작 런북 (`slopwow-produce`)

> 전역 정책·캐스트 외형·4대 안전선 정본은 루트 [`AGENTS.md`](../../../AGENTS.md)를 따릅니다.
> 이 스킬은 새 채팅에서 임시 스크립트 없이 `cli scout-global` → `cli prep-cuts` → `image-generator` → `cli publish-global` → `pytest` → `deploy-pages.ps1`까지 1회 완주하는 절차만 정의합니다.

---

## 절대 안전선 (위반 시 즉시 중단)

1. **유료 API 0원 잠금**: `SLOPTOON_ALLOW_PAID_API=1` 명시 승인 전에는 `artist.py`/`writer.py` 유료 Gemini API를 절대 호출하지 않습니다. 원화는 반드시 내장 `image-generator` 서브에이전트(`Generate ONCE only`)로 생성합니다.
2. **6개국 완전 동기화 락**: 신규 화는 반드시 `cli publish-global`로 `en`·`de`·`fr`·`es`·`zh`·`ko` 6개국 전체에 **동일 `episode_number`·동일 `story_key`·동일 순서**로 원자적 배포합니다. 글로벌 화에 `cli compose`나 `cli generate`를 사용하지 않습니다.
3. **금지 콘텐츠**: 미출시 하드코어(`hardcore`/`wowhardcore`/`하드코어`/`專家模式`), 한국판(`/ko/`) `역수출`·`레딧`, URL 내 `reddit`, 비한국어 툴팁의 `wowhead_item_id`·한글·스크린샷 경로, 공개 페이지 `r/...`·닉네임·길드명, `@slopwowtoon` 외 서브 X 핸들을 금지합니다.
4. **X 자동 업로드 정책 (사전 승인 완료)**: 신규 에피소드가 GitHub Pages에 라이브 배포(HTTP 200)된 직후 **`@slopwowtoon` X 계정에 자동 업로드**합니다(`data/x_kit/published_x.json` 중복 방지 원장 사용; 로그인 만료·CAPTCHA·인증 팝업 시 절대 우회하지 않고 즉시 중단 보고). 디시인사이드 등 기타 외부 커뮤니티 게시는 영구 중단 상태를 유지합니다.

---

## 경로 선택

- **경로 A (신규 오리지널 6개국 제작)**: 해외/국내 와우 포에버 커뮤니티 소재로 원화를 새로 그려 `#N` 6개국 동시 출시.
- **경로 B (기존 한국 `/` 에피소드 6개국 이식)**: `data/episodes/epXXX/`의 현대 2~2.5등신 SD 원화(`total_overlap_px == 0`)에서 말풍선을 무손실 제거해 원화 재성성 없이 6개국 동시 출시.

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

### 3. 사전 감사 & 컷 준비 (`cli prep-cuts`)
- **경로 B (한국 `/` 에피소드 이식)**:
  ```powershell
  python -m wow_sloptoon.cli prep-cuts data/raw_cuts/<story_key>/bundle.json --from-kr epXXX
  ```
  - 6개국 대본 감사 통과 후 `data/en/_clean_cuts/epXXX/cut_01..0N.png`를 무손실 추출합니다. 추출된 컷 1~2장을 `read_file`로 확인한 뒤 바로 **5단계**로 건너뜁니다.
- **경로 A — 1단계 (`cut_01` 앵커 브리프 생성)**:
  ```powershell
  python -m wow_sloptoon.cli prep-cuts data/raw_cuts/<story_key>/bundle.json
  ```
  - 6개국 대본 감사를 통과해야만 `data/raw_cuts/_new_refs/ref2/` 콤보 시트와 `cut_01_brief.txt`가 생성됩니다.
  - `cut_01_brief.txt` 전문을 그대로 `image-generator` 서브에이전트에 전달해 1회 생성합니다.
  - 생성된 이미지를 `read_file`로 직접 검수(2~2.5등신 SD, 순백 `#FFFFFF`, 무텍스트, 캐스트 외형 일치)한 뒤 `data/raw_cuts/enNNN/cut_01.png`로 저장합니다.

### 4. 2단계 (`cut_02..N` 병렬 생성 & 화자 좌우 실물 보정 — 경로 A 전용)
```powershell
python -m wow_sloptoon.cli prep-cuts data/raw_cuts/<story_key>/bundle.json --anchor data/raw_cuts/enNNN/cut_01.png
```
- 생성된 `cut_02_brief.txt`~`cut_0N_brief.txt`를 **최대 3컷씩 병렬 배치**로 `image-generator`에 전달합니다(`Generate ONCE only`).
- 모든 컷을 `read_file`로 직접 검수하고 `data/raw_cuts/enNNN/cut_02..0N.png`로 저장합니다.
- **필수 꼬리 점검(오늘 실전 교훈)**: 각 컷 이미지에서 실제 화자가 왼쪽/중앙/오른쪽 어디에 그려졌는지 눈으로 확인하고, `bundle.json`의 `tail_target`·`bubble_side`가 실제 화자 위치와 다르면 조판 전에 바로 수정합니다.

### 5. 6개국 원자적 조판·X 킷·사이트 빌드 (`cli publish-global`)
```powershell
python -m wow_sloptoon.cli publish-global data/raw_cuts/<story_key>/bundle.json --raw-dir <raw_dir>
```
- 내부에서 자동으로 수행되는 작업:
  1. 6개국 대본 재감사 + 전 6개국 동일 `#N`·`story_key` 동기화 검증.
  2. 스테이징 폴더에서 6개국 동시 조판(Q90 JPG, 말풍선·툴팁 겹침 `0px` 통과 시에만 일괄 커밋 — 중간 실패 시 0 오염).
  3. 단일 영문 `@slopwowtoon` X 업로드 킷(`data/x_kit/X_SETUP_AND_POSTS.md`) + 언어별 공유 팩 갱신.
  4. `site/` 정적 아카이브 재빌드 및 GitHub Pages 1 GB 여유 용량 출력.
- **실물 렌더링 검수**: `data/en/episodes/enNNN/page_1.jpg`, `data/zh/episodes/zhNNN/page_1.jpg`(번체 두부 `□` 0건 확인), `data/ko/episodes/koNNN/page_1.jpg`를 `read_file`로 직접 확인합니다.

### 6. 테스트·배포·라이브 실측 검증 & X (`@slopwowtoon`) 자동 업로드
```powershell
python -m pytest -v
powershell -ExecutionPolicy Bypass -File .\deploy-pages.ps1 -SkipBuild
gh api repos/slopwow/slopwow.github.io/pages/builds/latest --jq "{status, commit, updated_at, error}"
python -m wow_sloptoon.cli publish-x --queue-json
```
- `pytest -v` 100% 통과(6개국 편수·순서·번호·겹침 `0px`·금지어 0건·광고 준비 페이지 검증) 후 배포합니다.
- `status == "built"` 확인 뒤 `/`, `/en/`, `/de/`, `/fr/`, `/es/`, `/zh/`, `/ko/` 및 신규 `#N` 에피소드 페이지의 **HTTP 200**을 실측 검증합니다.
- **X (`@slopwowtoon`) 세로 스크롤 웹툰 스레드 자동 업로드 (기본 모드 `mode=thread`)**:
  - `python -m wow_sloptoon.cli publish-x --queue-json`으로 미게시 에피소드의 **`thread_tweets` 배열**(트윗 1: 제목+후크+`(1/N) 🧵👇`+`1_page_1.jpg` 링크 없음 → 중간 트윗: `(k/N) 👇`+`k_page_k.jpg` → 마지막 트윗: `(N/N)`+6개국 링크+해시태그+`N_page_N.jpg`, 모든 트윗 `<=280` 가중 글자)을 조회합니다. (구형 4장 그리드가 필요할 때만 `--mode single` 지정)
  - X API 키가 설정된 환경은 `python -m wow_sloptoon.cli publish-x --backend api`로 자동 답글 체인 스레드를 바로 게시합니다.
  - 로컬 Antigravity 채팅은 `chrome-devtools` MCP로 `https://x.com/compose/post`에 접속해 각 `thread_tweets[i]`를 순서대로 조립합니다:
    1. `i > 0`이면 `Add post` 버튼(`[data-testid="addButton"]`)을 클릭해 다음 스레드 칸(`tweetTextarea_{i}`)을 추가합니다.
    2. 해당 칸에 `type_text`로 텍스트 입력(해시태그가 끝이면 `press_key("Escape")`로 자동완성 닫기) → 해당 트윗의 `Add photos or video` → `Upload` 클릭 → Windows `열기` 창에서 `agent-desktop` MCP `desktop_batch`(`stop_on_error: true`)로 **해당 `image_path` 1장 경로를 `파일 이름(N):`에 `set-value` 후 `열기(O)` `click`**합니다.
    3. 모든 `N`개 트윗에 이미지 1장씩(`총 N장`) 첨부 완료 및 `Post all` 활성화를 확인한 뒤 `Post all` 클릭 → 토스트(또는 프로필 최상단 루트 트윗)의 라이브 URL을 `python -m wow_sloptoon.cli publish-x --record enNNN <live_root_tweet_url>`로 원장(`data/x_kit/published_x.json`)에 영구 기록하고 커밋·푸시합니다. (로그인 만료·CAPTCHA·인증 팝업 시 절대 우회하지 않고 즉시 중단 보고)

---

## 새 채팅 바로 실행용 마스터 프롬프트 (복사·붙여넣기)

```text
slopwow-produce 스킬을 사용해 SlopWowToon 글로벌 6개국(EN/DE/FR/ES/ZH/KO) 신규 에피소드 1편을 처음부터 끝까지 0원 파이프라인으로 제작·검수·테스트·배포·X(@slopwowtoon) 자동 업로드까지 완료해줘.
말투 원칙: references/slang_bible.md를 참고해 각국 와우 커뮤니티 실제 말투·줄임말·은어·파티창 구어체를 적극 사용하고, 어색한 번역투·정중한 교과서체는 배제할 것.
소재: scout-global로 와우 포에버 보편 갓스토리 자동 엄선 (직접 지정 시 여기에 주제/URL/한국 ep번호 입력)
```
