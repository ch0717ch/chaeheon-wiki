# storybook/ — 매일 어린이 그림책 한 권 (제목 → 출판용 PDF)

채팅에 **"동화책 만들어줘: <제목>"** (+ 레퍼런스 그림) 이라고 보내면 Claude 가
`.claude/skills/daily-storybook/SKILL.md` 순서대로 이야기 → 그림 → 양장 인쇄용 PDF 까지 만든다.

```
storybook/
  config.json            판형 후보(가로형 16종 랜덤), 종이, 양장 수치, CMYK, 글꼴 조합, AI 그림 설정, 판권·KC 정보
  strategy/              story.md(이야기) · art.md(그림체·AI·SVG) · print.md(양장·인쇄 사양)
  styles/<id>/           사용자가 준 레퍼런스 그림 + style.json (그림체 분석)
  books/<날짜>-<제목>/    book.json · story.md · art/ · out/(빌드 결과, git 제외)
  books/_sample/         예시 책 (SVG 모드 8쪽: 펼침면·양장 표지·면지)
  tools/sb.py            init / plan / chars / assets / render / build / check / peek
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
python3 storybook/tools/sb.py build <책>          # → out/print/*.pdf, out/preview/, out/contact.png, out/*_출판용.zip
```

## 결과물
| 파일 | 내용 |
|---|---|
| `표지_양장.pdf` | 싸바리 전개도 1장 (날개 15 · 판 · 홈 5 · 책등 · 홈 · 판 · 날개), CMYK |
| `본문.pdf` | 쪽마다 도련 3mm, 20/24쪽, 300dpi, CMYK(FOGRA39), 글꼴 임베드, 검정 글자 K100 겹쳐찍기 |
| `면지.pdf` | 펼침 면지 (앞·뒤 공통) |
| `제작사양서.txt` | 판형·쪽수·책등·전개도 치수·종이·인쇄소 확인 사항 |
| `미리보기_<제목>.pdf` | 화면용 펼침면 미리보기 |

AI 그림(PNG)과 `out/` 은 용량 때문에 git 에 올리지 않는다 (book.json·story.md·SVG·프롬프트 기록만 커밋).
