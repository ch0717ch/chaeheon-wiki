# 모은 도구 (출처 · 라이선스 · 쓰는 곳)

`bash storybook/tools/setup.sh` 가 세션마다 설치한다 (설치물은 .gitignore).

## 그림·PDF
| 도구 | 출처 | 라이선스 | 쓰는 곳 |
|---|---|---|---|
| resvg 0.51 | GitHub linebender/resvg 릴리스 바이너리 | Apache-2.0 / MIT | SVG → 300dpi PNG (필터·글꼴·이미지 지원) |
| ReportLab 5 | PyPI | BSD | PDF 조립, 한글 TTF 임베드, CMYK 글자, EAN-13 바코드 |
| pikepdf | PyPI (qpdf 기반) | MPL-2.0 | TrimBox/BleedBox, 출력 의도(FOGRA39) 넣기 |
| Pillow + ImageCms(LittleCMS), numpy | PyPI | HPND / BSD | RGB → CMYK 변환, 종이 질감, 크기 맞춤 |
| fontTools | PyPI | MIT | 글꼴 실제 글자 높이 측정(세로 가운데 맞춤) |
| Ghostscript 10, qpdf, poppler(pdftoppm·pdffonts·pdfimages) | Ubuntu apt | AGPL / Apache / GPL (도구로만 실행) | 미리보기 래스터, 글꼴·해상도·색공간 점검 |
| FOGRA39L_coated.icc | Ubuntu `colord-data` | 자유 배포 | 오프셋 코팅지 CMYK 변환 프로파일 |

## AI 그림 (레퍼런스 그림체 유지)
| 도구 | 비고 |
|---|---|
| `storybook/tools/imagegen.py` (자체) | Google Gemini 이미지 모델(Nano Banana Pro, `gemini-3-pro-image`) REST 직접 호출 — 참조 그림 최대 14장(그림체 + 캐릭터 시트), 4K 출력. OpenAI `gpt-image-1` 도 선택 가능 |
| 참고한 MCP 서버 | GitHub shinpr/mcp-image (Gemini/OpenAI), michaeljabbour/imagen-mcp, pistachiomatt/nanobanana-mcp, lansespirit/image-gen-mcp, labeveryday/gpt-image-mcp — 기능은 같고, 이 저장소는 MCP 설치 없이 스크립트로 같은 일을 한다 (클라우드 세션마다 바로 동작, 키는 네트워크 시크릿) |

키: 클라우드 환경의 네트워크 시크릿 (`generativelanguage.googleapis.com`, 헤더 `x-goog-api-key`) 또는 환경변수 `GEMINI_API_KEY`.

## 한글 글꼴 (GitHub google/fonts, 전부 SIL OFL 1.1 — 상업 출판·임베드 가능)
Jua · Gowun Dodum · Gowun Batang · Gaegu · Hi Melody · Gamja Flower · Poor Story · Cute Font · Dongle · Do Hyeon ·
Yeon Sung · Black Han Sans · Sunflower · Nanum Pen Script · Nanum Brush Script · Nanum Gothic · Nanum Myeongjo ·
Single Day · Song Myung · Stylish · Bagel Fat One · Gasoek One · Kirang Haerang · Gothic A1

## 참고한 프로젝트
- docxology/template_storybook (MIT): YAML 이야기 → 쪽별 그림 렌더 → contact sheet → ReportLab PDF 구조. 같은 흐름을 양장·CMYK·한글용으로 새로 짰다.
- 양장 전개도 공식: 판 = 본문 + 덮개 여유 3mm, 홈 5mm, 싸바리 15mm, 책등 = 본문 두께 + 판지×2 (Mixam·IngramSpark·국내 인쇄 블로그 공통 구조). 인쇄소 수치로 `config/print_spec.json hardcover` 조정.
