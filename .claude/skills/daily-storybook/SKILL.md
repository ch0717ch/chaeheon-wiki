---
name: daily-storybook
description: 사용자가 제목(과 레퍼런스 그림체)을 주면 어린이 그림책 한 권(본문 그림 장면 15~20쪽, 가로형 랜덤 판형, 양장 표지)을 시나리오 → 캐릭터 → 그림(레퍼런스 그림체, AI 이미지 생성 또는 SVG) → 인쇄용 CMYK PDF(본문·양장 싸바리 표지·면지) + 미리보기 + 제작사양서 + 압축파일까지 한 번에 만드는 루틴. 사용자가 "동화책 만들어줘", "그림책", "오늘의 동화책", "제목: …", "/daily-storybook" 라고 하거나 동화책 제목만 던져도 반드시 이 스킬을 따른다.
---

# 오늘의 동화책 (제목 → 출판용 PDF)

사용자는 **제목**만 준다 (레퍼런스 그림이 같이 올 수도 있다). **질문하지 말고 끝까지** 만든다.
방향 문서: `storybook/strategy/story.md`(이야기) · `art.md`(그림·레퍼런스 그림체·AI) · `print.md`(양장·인쇄). 처음에 셋 다 읽는다.
도구: `storybook/tools/sb.py`(조립), `storybook/tools/imagegen.py`(AI 그림). 예시 책: `storybook/books/_sample/`.

## 0단계 — 도구 준비 (세션마다 1번)
```bash
bash storybook/tools/setup.sh                       # resvg·ghostscript·FOGRA39·폰트 (이미 있으면 몇 초)
python3 storybook/tools/imagegen.py check           # AI 그림 가능 여부 (Gemini 키)
```
- check 통과 → **ai 모드**. 실패(키 없음·막힘) → **svg 모드**로 그대로 진행하고, 마지막 보고에 "AI 그림을 쓰려면 Gemini 키 저장 필요" 한 줄.
- 사용자가 ChatGPT(OpenAI) 그림을 원하면 `book.json image.provider = "openai"` (api.openai.com 허용 + 키 필요).

## 1단계 — 그림체 정하기
- 레퍼런스 그림을 줬으면 `art.md` 1절대로 `storybook/styles/<스타일id>/` 에 그림과 `style.json` 을 만든다 (그림을 직접 보고 분석).
- 안 줬으면 가장 최근 책의 `style` 을 이어 쓴다 (`ls -t storybook/books/*/book.json` → style). 그것도 없으면 이야기 분위기에 맞는 style.json 을 새로 만든다.

## 2단계 — 이야기 (story.md 순서)
1. logline·theme·등장인물(이름 2글자, 외형 고정 문장)·장면 수(15~20쪽, 펼침면 1~3개) 결정
2. 장면표(글 + 그림 + 구도 + 글 자리)를 `storybook/books/<날짜>-<슬러그>/story.md` 에 쓴다 (init 후 그 폴더에)
3. 글은 쪽당 1~3문장, `\n` 으로 숨 쉬는 자리에서 줄바꿈, 반복 구절 하나

## 3단계 — 책 폴더 만들기
```bash
python3 storybook/tools/sb.py init --title "<제목>" --scenes <장면수> [--spreads 6,12] --mode ai|svg --style <스타일id> --fonts <font_set>
```
- 판형은 **랜덤 가로형** (최근 판형 피함). 출력에 판형·쪽수·책등과 쪽 배치표가 나온다.
- `--fonts`: config.json `font_sets` 중 이야기 분위기 (round 포근 / jua 밝음 / crayon 손글씨 / classic 옛이야기 / lyric 밤·꿈 / pop 신남 / melody 자연 / chunky 씩씩).
- 그다음 `book.json` 을 채운다: `logline, theme, characters[{id,name,desc,look}], palette`, 쪽마다 `text`(또는 펼침면 `texts`)·`box`·`color`,
  ai 모드면 `prompt`(영어)·`cast`, 덤 쪽(dedication/think/author_note) 글, `cover`(title 줄바꿈·색·halo, byline, spine.color, back.text), endpaper.
- `python3 storybook/tools/sb.py plan <책>` 으로 쪽 번호·왼쪽/오른쪽·펼침면 위치를 확인 (오류가 나오면 펼침면 위치를 옮긴다).

## 4단계 — 그림
**ai 모드** (`art.md` 2절): 캐릭터 시트 → Read 로 확인 → `page <책> all` → **모든 쪽을 Read 로 직접 보고** 기준(art.md 검수 6개)에 걸리면 프롬프트를 고쳐 `--force` 재생성 → `cover` → `endpaper`.
**svg 모드** (`art.md` 5절): `characters.svg` → `sb.py chars` 로 확인 → 쪽 SVG → `sb.py render <책> p01` 로 하나씩 확인하며 진행 → cover.svg(토큰) → endpaper.svg.

## 5단계 — 조립·검수
```bash
python3 storybook/tools/sb.py build <책>          # 인쇄용 PDF 3종 + 미리보기 + contact.png + cover_guide.png + 사양서 + zip
```
- `out/contact.png`(전체 펼침면)와 `out/cover_guide.png`(전개도)를 **Read 로 직접 본다**:
  글이 그림의 얼굴·중요한 곳을 가리는지, 글이 읽히는지(어두운 곳은 light/panel/halo), 펼침면 가운데에 얼굴이 걸리는지,
  표지 제목이 홈·가장자리에 붙지 않았는지, 책등 글자가 보이는지.
- 자세히 볼 쪽은 `sb.py peek <책> 7` (→ `out/peek_7.png`).
- 문제가 있으면 book.json/그림을 고치고 build 다시. `[점검 메모]` 의 ISBN·KC 경고는 사용자 몫이라 보고만 한다.
- `sb.py check <책>` 이 통과해야 끝 (4의 배수, 펼침면 위치, 글꼴 임베드, 300dpi, CMYK, TrimBox).

## 6단계 — 전달
1. 커밋·푸시: 책 폴더의 `book.json`, `story.md`, `art/*.svg`, `art/_prompts.jsonl`, 새 `storybook/styles/<id>/` (AI 그림 PNG 와 out/ 은 .gitignore — 용량 때문)
2. `SendUserFile`: 압축파일 `out/<제목>_<날짜>_출판용.zip` (attach) + `out/contact.png` (render). 사용자는 폰으로 받는다.
3. 채팅 보고 (짧게): 제목 · 한 줄 줄거리 · 판형(가로×세로) · 본문 쪽수(그림 장면 수) · 책등 두께 · 그림 모드(ai/svg) · 사용자 확인 필요(ISBN, KC 표시, 인쇄소 전개도 수치).

## 규칙
- 실존 캐릭터·브랜드·유명 그림책을 베끼지 않는다. 레퍼런스는 **그림체**만 따르고 그 그림의 캐릭터·구도를 복제하지 않는다.
- 사용자에게 내용을 직접 복사·붙여넣기 해 달라고 하지 않는다 (CLAUDE.md).
- 같은 날 두 번째 책이면 폴더 이름이 달라지도록 `--slug` 를 다르게.
