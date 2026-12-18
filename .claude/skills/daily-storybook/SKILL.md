---
name: daily-storybook
description: 사용자가 제목(과 레퍼런스 그림체)을 주면 어린이 그림책 한 권(유아 24~32쪽 / 초등 저학년 32~40쪽, 가로형 랜덤 판형, 양장 표지)을 storybook/RULES.md 의 단계(기획·초안 → 바이블·시범컷 → 본삽화 → PDF 빌드 → QA → 아카이빙 → 부가 자산)와 승인 게이트대로 만드는 루틴. 결과는 인쇄용 CMYK PDF(본문·양장 싸바리 표지·면지) + 미리보기 + QA 리포트. 사용자가 "동화책 만들어줘", "그림책", "오늘의 동화책", "제목: …", "단계 1: 기획·초안" 같은 단계 명령, "/daily-storybook" 라고 하거나 동화책 제목만 던져도 반드시 이 스킬을 따른다.
---

# 오늘의 동화책 (제목 → 출판용 PDF)

**규칙은 `storybook/RULES.md` 가 최우선**이다. 처음에 RULES.md 와 `storybook/strategy/` 의 story.md · art.md · print.md 를 읽는다.
도구: `storybook/tools/sb.py`(조립·원고·QA·아카이브), `storybook/tools/imagegen.py`(AI 그림). 예시 책: `storybook/books/_sample/`.

## 몇 단계까지 하나
- 사용자가 `단계 N: …` 이라고 하면 **그 단계만** 하고 멈춘다.
- 제목만 주면 **단계 1~2** 까지 하고 승인을 기다린다 (초안·바이블·시범컷을 보여 준다).
- "PDF 까지", "끝까지", "v2 PDF 줘"처럼 결과물을 바로 달라고 하면 1~6 을 이어서 하고, 승인 항목(🔒)은 보고에 "확인 필요"로 남긴다.
- 단계 7(부가 자산)은 시범 PDF 를 사용자가 승인한 뒤에만.
- 사용자에게 내용을 직접 복사·붙여넣기 해 달라고 하지 않는다 (CLAUDE.md).

## 0단계 — 도구 준비 (세션마다 1번)
```bash
bash storybook/tools/setup.sh                       # resvg·ghostscript·FOGRA39·폰트 (이미 있으면 몇 초)
python3 storybook/tools/imagegen.py check           # AI 그림 가능 여부 (Gemini 키)
```
- check 통과 → **ai 모드**. 실패(키 없음·막힘) → **svg 모드**로 진행하고, 보고에 "AI 그림을 쓰려면 환경 설정에 Gemini 키 저장 필요" 한 줄.

## 단계 1: 기획·초안 🔒
1. **target_age** 정하기: 사용자가 말한 연령, 없으면 `toddler`. 프리셋(`config.json age_presets`)으로 쪽수·펼침면당 문장/글자 수가 정해진다.
2. **IP 점검**: 실존 캐릭터·브랜드·유명 그림책과 겹치는 설정이면 바꾼다 (오리지널만).
3. logline·theme·등장인물(이름 2글자, 외형 고정 문장)·장면 수 결정 → `sb.py init` 으로 책 폴더 →
   장면표를 `story.md` 에, 글·상자·표지를 `book.json` 에 (`version: "v1"`, `target_age`).
   ```bash
   python3 storybook/tools/sb.py init --title "<제목>" --scenes <장면수> [--spreads 6,12] --mode ai|svg --style <스타일id> --fonts <font_set>
   python3 storybook/tools/sb.py plan <책>          # 쪽 번호·왼쪽/오른쪽·펼침면 위치
   ```
4. 글은 소리 내어 읽기 좋게: 의성어·의태어·반복 구절, 띄어쓰기 단위 리듬. 유아는 한자어·추상어를 빼고 펼침면당 1~2문장·45자 이내.
5. `python3 storybook/tools/sb.py manuscript <책> --draft` → `manuscript/draft_v0.json` (이후 절대 덮어쓰지 않음).
6. **멈춤**: 장면표·초안을 보여 주고 승인을 기다린다.

## 단계 2: 바이블·시범컷 🔒
1. 그림체: 레퍼런스를 줬으면 `art.md` 1절대로 `storybook/styles/<id>/` 를 만든다. 없으면 최근 책 style 을 이어 쓴다.
2. `bible/style_bible.json` (매체 1개 고정, 조명, 팔레트 hex ≤5, 금지 요소, 글 안전 영역)과
   `bible/characters.json` (인물마다 `immutable_traits`, `_en` 영어판) — `approval.status: "pending"`.
3. 시범컷 2장만: 캐릭터 기준컷(ai: `imagegen.py sheet` / svg: `characters.svg` → `sb.py chars`) + 표지(`cover`).
4. **멈춤**: 바이블·시범컷 승인을 기다린다. 승인되면 두 파일의 `approval` 을 `approved` 로.

## 단계 3: 본삽화 생성
- **ai 모드** (`art.md` 2절): `imagegen.py page <책> all` → **모든 쪽을 Read 로 직접 보고** art.md 검수 6개에 걸리면 프롬프트를 고쳐 `--force` → `endpaper`. 바이블이 프롬프트에 자동으로 들어간다.
- **svg 모드** (`art.md` 5절): 쪽 SVG → `sb.py render <책> p01` 로 하나씩 확인 → cover.svg(토큰) → endpaper.svg.
  입체감은 몸통 도형에 `data-vol="1"`(둥근 몸) / `"down"`(옷) 을 붙이면 자동 음영, 쪽 마감은 book.json `finish`(grade·vignette·skip).
- 그림을 다시 만들기 전에 기존 파일은 `_backup/` 으로.

## 단계 4: PDF 빌드
```bash
python3 storybook/tools/sb.py build <책>     # → output/preview/<제목>_<버전>_{본문,표지_양장,면지,미리보기}.pdf + 제작사양서 + 표지전개도_검수.png
```
- 결과는 `output/preview/` 에만. output/final 로 옮기지 않는다. 압축파일은 사용자가 원할 때만 `--zip`.
- `reports/fonts_license.txt` 가 같이 만들어진다.

## 단계 5: QA 검수 🔒
- `reports/qa_report.md` 의 **실패(❌)는 모두 고친다**: 글자·문장 수 초과, 안전 여백 침범, 대비 3:1 미만, 해상도·왜곡·임베드.
  경고(⚠️)는 고칠 수 있으면 고치고, ISBN·KC 처럼 사용자 몫이면 보고만.
- `out/contact.png`(전체 펼침면)와 `out/cover_guide.png`(전개도)를 **Read 로 직접 본다**:
  글이 얼굴·중요한 곳을 가리는지, 글이 읽히는지, 펼침면 가운데에 얼굴이 걸리는지, 표지 제목이 홈·안전선에 붙지 않았는지.
  자세히 볼 쪽은 `sb.py peek <책> 7`.
- `sb.py check <책>` 통과 (4의 배수, 펼침면 위치, 글꼴 임베드, 300dpi, CMYK, TrimBox).
- 사람 확인 5개는 사용자 몫 → **멈춤**.

## 단계 6: 아카이빙
- 원고를 확정하면 `sb.py manuscript <책> --final [파일]` (story_final.json, 이전 판은 `_backup/`, locked 보존, `notes` 에 수정 사유).
- `python3 storybook/tools/sb.py archive <책>` → `archive/revision_log.md` · `generation_manifest.json` · `publish_meta.json/.md`.
  publish_meta.json 의 소개 3줄·400자 소개·키워드·KDC 후보·AI 고지 초안을 채우고 다시 `archive`.
  generation_manifest 에는 Claude 모델의 정확한 ID 를 쓰지 않는다 (일반 이름만).

## 단계 7: 부가 자산 (시범 PDF 승인 후에만)
- `extras/reading_guide.pdf` 2쪽 (질문 3 · 그리기/잇기 활동 1 · 소리 내어 읽기 팁 3), `extras/blog_post_draft.md` (네이버 육아 블로그: 제목 3, 키워드 5~7, 추천 이미지 쪽, 본문 전문 금지).

## 전달
1. 커밋·푸시: `book.json`, `story.md`, `art/*.svg`·`art/_prompts.jsonl`, `bible/`, `manuscript/`, `reports/`, `archive/`, 새 `storybook/styles/<id>/`.
   AI 그림 PNG·`out/`·`output/`·`_backup/` 은 .gitignore (용량).
2. `SendUserFile`: **PDF 를 하나씩** (미리보기 render, 본문·표지·면지 attach) + `out/contact.png`. 압축파일은 요청할 때만.
3. 채팅 보고 (짧게): 제목 · 한 줄 줄거리 · 대상 연령 · 판형 · 쪽수 · 책등 · 그림 모드 · QA 결과 ·
   **확인 필요**(바이블 승인, 사람 확인 5개, ISBN·정가·유통처·KC, AI 고지 문구, 인쇄소 전개도 수치).

## 규칙 요약
- 레퍼런스는 **그림체**만 따르고 그 그림의 캐릭터·구도를 복제하지 않는다.
- 같은 날 두 번째 책이면 `--slug` 를 다르게. 같은 책의 새 판이면 book.json `version` 을 올린다 (v2, v3 …).
