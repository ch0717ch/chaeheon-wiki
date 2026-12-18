# CLAUDE.md

이 저장소에는 세 가지가 들어 있다.

1. 채헌위키 웹앱 (Next.js) — `app/`, `components/`, `lib/`, `supabase/`. 자세한 내용은 README.md.
2. 네이버 블로그 3개(1번 비즈니스·경제 / 2번 대학생활 / 3번 게임·IT)의 글 자동 작성 루틴 — `blog/`.
3. 어린이 그림책(양장) 매일 제작 루틴 — `storybook/`.

## 블로그 루틴

사용자가 **"오늘의 블로그 글 발행해줘"**, **"오늘의 키워드"** 등으로 요청하면
`.claude/skills/daily-blog/SKILL.md` 의 순서를 질문 없이 끝까지 실행한다.
블로그 3개 × 글 3개, 블로그별 압축파일 3개. 방향은 `blog/strategy/`, 설정은 `blog/blogs.json`, 예시는 `blog/posts/<biz|campus|tech>/2026-10-02/`.

## 테크풀이 (Blogspot)

사용자가 **"테크풀이 오늘의 키워드"** 처럼 테크풀이(구글 블로그스팟)를 지정하면 daily-blog 스킬의 같은 순서로,
`blog/posts/techpuli/<날짜>/` 에 **글 2개**(개수를 따로 말하면 그 수)를 만든다. 방향은 `blog/strategy/techpuli.md`
(구글 제목 규칙, meta.json `description` 필수, 태그는 Blogger 라벨). 네이버 3번 블로그와 같은 주제를 그대로 옮기지 않는다.

## 동화책 (그림책 출판)

규칙은 **`storybook/RULES.md`** (사용자 지정 출판 파이프라인 규칙 — 다른 문서보다 우선). 순서는 `.claude/skills/daily-storybook/SKILL.md`.
- 단계 명령: `단계 1: 기획·초안` · `단계 2: 바이블·시범컷` · `단계 3: 본삽화 생성` · `단계 4: PDF 빌드` · `단계 5: QA 검수` · `단계 6: 아카이빙` · `단계 7: 부가 자산`.
  말한 단계만 하고 멈춘다. 단계 1·2·5 는 사용자 승인 전에는 다음으로 넘어가지 않는다.
- 제목만 주면 단계 1~2 까지 하고 승인을 기다린다. "PDF 까지 / 끝까지 / v2 PDF 줘"처럼 결과물을 바로 달라고 하면
  1~6 을 이어서 하고 승인 항목은 "확인 필요"로 보고한다. 단계 7(부가 자산)은 시범 PDF 승인 후에만.
- 대상 연령 프리셋(`toddler` 24~32쪽·펼침면당 1~2문장·20~45자 / `early_elem` 32~40쪽·2~4문장·50~110자), 가로형 판형 매번 랜덤, 양장(싸바리) 표지, 인쇄용 CMYK PDF.
- 원고 보호: `manuscript/draft_v0.json` 덮어쓰기 금지, `story_edited.json`·`locked` 항목 보호, 고치기 전 `_backup/` 타임스탬프 복사.
- 빌드 결과는 책 폴더 `output/preview/` 에만 (output/final 자동 이동 금지). QA 는 `reports/qa_report.md`. 결과는 **PDF 파일을 하나씩** 보낸다 (압축파일은 요청할 때만, `build --zip`).
- 그림은 사용자가 준 레퍼런스 그림체(`storybook/styles/<id>/`)와 책의 `bible/` 을 따른다. 인쇄 수치는 `storybook/config/print_spec.json`, 그 밖의 설정은 `storybook/config.json`, 방향은 `storybook/strategy/`, 예시는 `storybook/books/_sample/`.

## 사용자 고정 규칙 (모든 세션에서 반드시 지킬 것)

- **사용자에게 "직접 복사해서 붙여넣어 달라"고 요청하는 것은 영구 금지.** 웹페이지·블로그 글·문서 내용이 필요하면
  Claude가 가진 도구(Claude in Chrome `mcp__claude-in-chrome__*`, 내장 브라우저, WebFetch, 검색 등)로 직접 읽는다.
  "붙여넣기가 가장 빠르다" 같은 제안도 하지 않는다.
- 참고 글을 읽어야 하는 작업은 Claude in Chrome을 먼저 쓴다 (도구가 지연 로딩이면 ToolSearch 로 `claude-in-chrome` 을 한 번에 불러온다).
  이 세션에 그 도구가 없거나 사이트가 막혀 있으면, 막힌 지점과 사용자가 켜야 할 것(크롬 확장 연결, 네트워크 허용 도메인)만 짧게 알리고
  읽기에 의존하지 않는 나머지 작업은 계속 진행한다.
- 사용자의 블로그스팟: 테크풀이 https://solving-it-tech.blogspot.com — 글 형식·검색 설명·라벨 작성법은 이 블로그의 실제 글
  (예: https://solving-it-tech.blogspot.com/2026/10/gta-6-5.html)을 읽고 따른다. 네이버식 post.html 형식으로 만들지 않는다.
