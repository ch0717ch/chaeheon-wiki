# 동화책 출판 자동화 파이프라인 규칙

사용자가 준 규칙(2026-12-18)을 이 저장소 경로에 맞춘 것. **SKILL.md·strategy/ 보다 이 문서가 우선**한다.
"프로젝트 폴더" = `storybook/books/<날짜>-<슬러그>/` (책 한 권).

## 0. 폴더 구조

```
storybook/config/print_spec.json   인쇄·POD 규격 (판형 후보, 도련, dpi, 종이 두께, 양장 수치, 대비·색역 기준). 수치는 코드에 하드코딩 금지
storybook/config.json              일반 설정 (판권·AI 고지 문구, 연령 프리셋, 글꼴 조합, AI 그림, 동시 작업 수)
books/<책>/
  book.json          조판 설정 (쪽 배치·글 상자·색·표지). version, target_age
  story.md           장면표 (사람이 읽는 기획서)
  bible/             style_bible.json · characters.json  ← 사용자 승인 필요
  manuscript/        draft_v0.json(최초 초안, 덮어쓰기 금지) · story_edited.json(사람 수정본) · story_final.json(확정)
  art/               그림 원본 (= assets/images). SVG·AI PNG·_prompts.jsonl
  _backup/           수정 전 타임스탬프 복사본 (git 제외)
  reports/           qa_report.md · fonts_license.txt
  archive/           revision_log.md · generation_manifest.json · publish_meta.json/.md
  extras/            reading_guide.pdf · blog_post_draft.md  (시범 PDF 승인 후에만)
  output/preview/    빌드 결과 (검수 대기)  ← 빌드는 여기에만 쓴다
  output/final/      사용자 승인 후 사람이 옮긴다 (자동 이동 금지)
  out/               렌더 캐시·검수 이미지 (git 제외)
```

## 1. 연령 프리셋과 원고 보호

| target_age | 전체 쪽수 | 펼침면당 문장 | 펼침면당 글자(띄어쓰기 포함) | 본문 글자 | 글 |
|---|---|---|---|---|---|
| `toddler` 유아 | 24~32 (4의 배수) | 1~2 | 20~45자 | 26pt | 의성어·의태어·반복 구문 적극, 한자어·추상어 배제 |
| `early_elem` 초등 저학년 | 32~40 (4의 배수) | 2~4 | 50~110자 | 17pt | 기승전결 명확, 쉬운 구어체, 정확한 맞춤법 |

- 프리셋 값은 `config.json age_presets` 에 있다. 펼침면 = 마주 보는 두 쪽(짝수 왼쪽 + 홀수 오른쪽).
- 문장은 **소리 내어 읽었을 때 리듬**이 좋아야 한다. 띄어쓰기 단위로 끊어 읽어 보고 어색하면 고친다.
- 실존 IP(캐릭터·브랜드·유명 그림책)와 겹치지 않는 **오리지널**만. 기획 때 비슷한 작품이 떠오르면 설정을 바꾼다.
- 원고 보호 (`tools/sblib/manuscript.py` 가 강제):
  - `draft_v0.json` 은 한 번 만들면 **절대 덮어쓰지 않는다** (`sb.py manuscript --draft` 가 거부).
  - `story_edited.json` 은 사람이 고치는 파일 — 도구가 쓰지 않는다. 있으면 빌드 글의 1순위.
  - `story_final.json` 을 다시 쓸 때는 `_backup/` 에 타임스탬프 복사 후, `"locked": true` 항목은 그대로 둔다.
  - 빌드 글 순서: story_edited > story_final > book.json.
  - book.json·그림을 크게 바꾸기 전에도 `_backup/` 에 복사한다.

## 2. 바이블 (그림 일관성) — 사용자 승인 게이트

- `bible/style_bible.json`: 매체 1개 고정(혼용 금지), 조명 방향, 팔레트 hex **5개 이하**, 금지 요소, 글 안전 영역.
- `bible/characters.json`: 인물마다 `immutable_traits` (얼굴·복장·소품 색처럼 절대 바뀌면 안 되는 것).
- 두 파일 모두 `approval.status` 가 `approved` 가 될 때까지(사용자 승인) **캐릭터 기준컷 1장 + 표지 시범컷 1장만** 만들고 멈춘다.
- AI 모드에서 `imagegen.py` 는 바이블을 프롬프트에 자동으로 넣는다 (매체·조명·팔레트·금지 요소·불변 특징·글 자리).

## 3. 인쇄 규격 (config/print_spec.json 에서만 읽는다)

- 그림 해상도 300dpi 미만 경고, 150dpi 미만 중단. 전체 쪽수는 4의 배수.
- 책등 = 종이 두께 × (쪽수/2) + 면지 + 판지 2장 + 여유, 0.5mm 올림 (`spine_formula`).
- 형광·고채도 색은 CMYK 변환 시 탁해지므로 경고 (ΔE > `gamut_warn_delta_e`).
- 글꼴은 임베드 + 서브셋 확인. 상업 이용 가능한 글꼴만 (현재 전부 Google Fonts OFL 1.1) → `reports/fonts_license.txt` 에 기록.
- 줄바꿈은 어절 단위 (`word-break: keep-all` — 어절 중간에서 자르지 않음). 한 어절이 상자보다 길면 글자를 줄이고 그래도 넘치면 실패.
- **대비·안전 여백 미달은 실패**: 글-배경 대비 3:1 미만 실패 · 4.5:1 미만 경고, 글이 안전 여백(사방 12mm + 제본 쪽 8mm)을 침범하면 실패.
- 판권지: 제목·글/그림·펴낸날·판형·펴낸곳/유통처·**정가 자리·ISBN 자리**(비어 있으면 빈칸으로 남김)·**AI 활용 고지**(config `credit.ai_notice`)·저작권·KC.

## 4. QA (단계 5)

`sb.py build` 가 `reports/qa_report.md` 를 만든다.
- 자동: 글자 수·문장 수 초과, 안전 여백 침범, 대비, 누락 파일, DPI, 왜곡(가로세로 ppi 차이), 파일 크기 이상치, 글꼴 임베드·서브셋,
  고채도 색, 맞춤법 일관성(따옴표 “ ”·말줄임표 …·해요체/해라체), 이름 오타 의심, 3회 이상 반복 단어 + 대체 후보.
- 사람 확인 5개 (체크박스, 사용자 몫):
  - [ ] 표지·본문 전반에서 주인공 얼굴·복장·소품 색상이 동일한가
  - [ ] 손가락·발·사물 형태 깨짐, 의도치 않은 알파벳·외계어 노이즈가 없는가
  - [ ] 글이 올라간 자리의 배경이 너무 복잡해 가독성이 떨어지지 않는가
  - [ ] 실제 출력 사이즈로 100% 확대했을 때 깨지거나 뿌연 컷이 없는가
  - [ ] 제목·저자·판권지·ISBN·바코드 영역에 오탈자나 겹침이 없는가
- 결과는 `output/preview/` 에만. **output/final 로 자동 이동 금지.**

## 5. 아카이브 (단계 6) — `sb.py archive <책>`

- `archive/revision_log.md`: draft_v0 ↔ 확정본 차이, 사람 수정 횟수, 수정 사유(story_final `notes`).
- `archive/generation_manifest.json`: 만든 도구(일반 이름만 — 모델의 정확한 ID 는 쓰지 않음), 그림 방식, 프롬프트 버전, 시각, 파일 sha256.
- `archive/publish_meta.json/.md`: 제목/부제, 대상 연령, 소개 3줄 + 400자, 작가 소개, 키워드, KDC 후보(참고용), 내용 요약, 중립적·사실적 AI 활용 고지 초안.

## 6. 부가 자산 (단계 7) — 시범 PDF 승인 후에만

- `extras/reading_guide.pdf` (2쪽): 질문 3개, 그리기/잇기 활동 1개, 소리 내어 읽기 팁 3개.
- `extras/blog_post_draft.md`: 네이버 육아 블로그용 — 제목 후보 3개, 키워드 5~7개, 추천 이미지 쪽, **본문 전문 금지**.

## 7. 자원 관리

- 파일은 `with`/`try-finally` 로 닫는다. 동시 작업은 `config.json runtime.max_workers`(최대 2).
- 쪽마다 따로 저장(렌더 캐시 `out/png/<이름>.png + .key`) → 다시 돌리면 바뀐 쪽만 그린다(기본 재개).
- 임시 파일(렌더 중간 PNG/SVG, 검수용 래스터)은 빌드 끝에 지운다.

## 8. 단계 명령

사용자가 아래처럼 말하면 그 단계만 하고 멈춘다. 🔒 = 사용자 승인 없이는 다음 단계로 가지 않는다.

| 명령 | 하는 일 | 끝나면 |
|---|---|---|
| `단계 1: 기획·초안` | target_age 확인 → IP 겹침 점검 → 장면표(story.md) → `book.json` → `sb.py manuscript --draft` | 🔒 멈춤 (초안 검토) |
| `단계 2: 바이블·시범컷` | bible 두 파일 → 캐릭터 기준컷 + 표지 시범컷만 | 🔒 멈춤 (바이블 승인) |
| `단계 3: 본삽화 생성` | 모든 쪽 그림 (승인된 바이블로) | 계속 가능 |
| `단계 4: PDF 빌드` | `sb.py build` → output/preview + fonts_license | 단계 5 로 |
| `단계 5: QA 검수` | qa_report 확인·자동 실패 수정 | 🔒 멈춤 (사람 확인 5개) |
| `단계 6: 아카이빙` | `sb.py archive` | — |
| `단계 7: 부가 자산` | reading_guide.pdf · blog_post_draft.md | 시범 PDF 승인 후에만 |

- 제목만 주고 단계를 말하지 않으면: **단계 1~2** 까지 하고 승인을 기다린다.
  단, 사용자가 "끝까지", "PDF 까지", "v2 PDF 줘"처럼 결과물을 바로 달라고 하면 1~6 을 이어서 하고
  🔒 항목(바이블 승인·사람 확인 5개)은 보고에 "확인 필요"로 남긴다. 7은 하지 않는다.
- 사용자에게 내용을 직접 복사·붙여넣기 해 달라고 하지 않는다 (CLAUDE.md).
