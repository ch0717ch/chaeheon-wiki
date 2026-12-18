# storybook/ — 매일 어린이 그림책 한 권 (제목 → 출판용 PDF)

채팅에 **"동화책 만들어줘: <제목>"** (+ 레퍼런스 그림) 이라고 보내면 Claude 가
**`RULES.md`(출판 파이프라인 규칙)** 와 `.claude/skills/daily-storybook/SKILL.md` 순서대로 만든다.
단계 명령: `단계 1: 기획·초안` → `단계 2: 바이블·시범컷` 🔒 → `단계 3: 본삽화 생성` → `단계 4: PDF 빌드` → `단계 5: QA 검수` 🔒 → `단계 6: 아카이빙` → `단계 7: 부가 자산`.

```
storybook/
  RULES.md               출판 파이프라인 규칙 (연령 프리셋·원고 보호·바이블·인쇄 규격·QA·아카이브·단계 명령) — 최우선
  config/print_spec.json 인쇄 규격: 판형 후보(가로형 16종 랜덤), 도련·dpi, 종이 두께, 양장 수치, CMYK, 대비·색역 기준
  config.json            판권·AI 고지·KC 정보, 연령 프리셋, 글꼴 조합, AI 그림 설정, 동시 작업 수
  strategy/              story.md(이야기) · art.md(그림체·AI·SVG) · print.md(양장·인쇄 사양)
  styles/<id>/           사용자가 준 레퍼런스 그림 + style.json (그림체 분석)
  books/<날짜>-<제목>/    book.json · story.md · bible/ · manuscript/ · art/ · reports/ · archive/ · output/preview/(빌드 결과, git 제외)
  books/_sample/         예시 책 (SVG 모드 8쪽: 펼침면·양장 표지·면지)
  tools/sb.py            init / plan / chars / assets / render / manuscript / build / check / peek / archive
  tools/imagegen.py      AI 그림 (Gemini 기본, OpenAI 선택) — 레퍼런스 그림체 + 캐릭터 시트 유지
  tools/setup.sh         도구 설치 (resvg, ghostscript, qpdf, FOGRA39, 한글 OFL 폰트)
  tools/assets/common-defs.svg   SVG 모드 공용 필터·그라데이션·심볼
  TOOLS.md               모은 도구와 출처·라이선스
```

## 수동 실행
```bash
bash storybook/tools/setup.sh
python3 storybook/tools/sb.py init --title "꼬마 곰 보리의 첫눈" --scenes 16 --spreads 7 --mode ai --style <id>
python3 storybook/tools/imagegen.py sheet <책> bori
python3 storybook/tools/imagegen.py page <책> all
python3 storybook/tools/imagegen.py cover <책>
python3 storybook/tools/sb.py manuscript <책> --draft   # 최초 초안 보존 (draft_v0.json)
python3 storybook/tools/sb.py build <책>          # → output/preview/<제목>_<버전>_*.pdf, reports/qa_report.md (zip 은 --zip)
python3 storybook/tools/sb.py archive <책>        # → archive/ (개정 기록·생성 기록·출판 메타)
```

## 결과물
| 파일 | 내용 |
|---|---|
| `표지_양장.pdf` | 싸바리 전개도 1장 (날개 15 · 판 · 홈 5 · 책등 · 홈 · 판 · 날개), CMYK |
| `본문.pdf` | 쪽마다 도련 3mm, 20/24쪽, 300dpi, CMYK(FOGRA39), 글꼴 임베드, 검정 글자 K100 겹쳐찍기 |
| `면지.pdf` | 펼침 면지 (앞·뒤 공통) |
| `<제목>_<버전>_제작사양서.txt` | 판형·쪽수·책등·전개도 치수·종이·인쇄소 확인 사항 |
| `<제목>_<버전>_미리보기.pdf` | 화면용 펼침면 미리보기 |
| `reports/qa_report.md` | 자동 점검(실패·경고) + 사람 확인 5개 |

AI 그림(PNG)·`out/`·`output/`·`_backup/` 은 용량 때문에 git 에 올리지 않는다 (book.json·story.md·SVG·bible·manuscript·reports·archive·프롬프트 기록만 커밋).
결과는 `output/preview/` 에만 생기고, 사용자가 승인하면 사람이 `output/final/` 로 옮긴다.
