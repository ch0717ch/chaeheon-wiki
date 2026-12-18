# 그림 — 사용자가 준 레퍼런스 그림체대로 그리기

그림은 **사용자가 준 레퍼런스 그림체**를 따른다. 인터넷에서 그림을 받아 쓰지 않는다.
두 가지 모드가 있고, 결과 PDF 조립은 같다 (`sb.py build`).

| 모드 | 언제 | 그림 파일 | 도구 |
|---|---|---|---|
| **ai** (기본) | `imagegen.py check` 가 통과할 때 (Gemini 키 저장됨) | `art/p01.png` … | `storybook/tools/imagegen.py` |
| **svg** (대체) | 키가 없거나 막혔을 때 | `art/p01.svg` … | Claude 가 SVG 를 직접 그림 + `common-defs.svg` |

## 1. 레퍼런스 그림체 받기 → `storybook/styles/<스타일id>/`

1. 사용자가 그림을 채팅에 첨부하면:
   - 첨부가 디스크 파일로 보이면(경로가 있거나 `find / -newer storybook/config.json -iname '*.png' -o -iname '*.jp*g' -o -iname '*.webp' 2>/dev/null | grep -v storybook` 로 찾아지면)
     → `storybook/styles/<스타일id>/ref1.png …` 로 복사한다.
   - 디스크에 없으면: 이미지를 직접 보고 아래 style.json 의 `prompt` 를 최대한 자세히 쓰고 `refs` 는 비운다.
     그리고 채팅에 한 줄: "레퍼런스 원본을 GitHub 저장소 `storybook/styles/<스타일id>/` 에 올려 주면 그림체가 더 똑같아진다."
     (파일 업로드 안내일 뿐, 내용을 복사·붙여넣기 해 달라는 요청은 하지 않는다)
2. `style.json` 을 쓴다 (Claude 가 그림을 보고 분석):
```json
{
  "name": "포근한 색연필 수채",
  "refs": ["ref1.png", "ref2.jpg"],
  "prompt": "Soft watercolor and coloured-pencil children's illustration on textured cream paper. Loose, slightly wobbly brown pencil outlines, transparent washes with visible granulation, warm muted palette (dusty pink, sage green, ochre, sky blue), round chubby characters with dot eyes and rosy cheeks, simple backgrounds with lots of white space, gentle afternoon light, no hard shadows.",
  "palette": ["#e9b8a8", "#a9c3a0", "#e2b45c", "#9cc3dc", "#6b4f3a"],
  "notes": "선은 진한 갈색, 검정 금지. 배경은 단순하게, 하늘은 종이색이 비치게."
}
```
   - `prompt` 는 영어로: 재료(수채/과슈/색연필/디지털 플랫/판화…), 선(두께·색·흔들림), 채색(번짐·질감), 색, 인물 비례(머리:몸), 눈·코 그리는 법, 배경 밀도, 빛.
   - 같은 그림체로 계속 만들면 `book.json` 의 `"style"` 에 같은 id 를 쓴다. 레퍼런스를 안 주면 가장 최근 책의 style 을 이어 쓴다.
3. svg 모드에서도 style.json 을 먼저 쓰고, 그 팔레트·선·질감 규칙대로 SVG 를 그린다 (5절).

## 2. AI 모드 순서

```bash
python3 storybook/tools/imagegen.py check                     # 키·모델 확인 (실패하면 svg 모드)
python3 storybook/tools/sb.py init --title "…" --scenes 16 --mode ai --style <스타일id> [--spreads 7]
# book.json: characters[].look, pages[].prompt/cast/text/box, cover.*_prompt, endpaper.prompt 채우기
python3 storybook/tools/imagegen.py sheet <책> <캐릭터id>       # 캐릭터마다 → art/ref/<id>.png → Read 로 확인
python3 storybook/tools/imagegen.py page  <책> all            # 모든 쪽 (이미 있으면 건너뜀)
python3 storybook/tools/imagegen.py page  <책> p07 --force --prev   # 마음에 안 드는 쪽만 다시
python3 storybook/tools/imagegen.py cover <책>                 # cover_front.png / cover_back.png
python3 storybook/tools/imagegen.py endpaper <책>
python3 storybook/tools/sb.py build <책>
```

### 캐릭터 고정 (가장 중요)
- `characters[].look` = **영어 외형 고정 문장**: 종/나이/체형, 털·피부색, 눈 모양, 옷(색·무늬), 소품. 매 쪽 프롬프트에 그대로 붙는다.
  예: `"a small round brown bear cub, cream muzzle, tiny black dot eyes, rosy cheeks, red-and-yellow striped scarf, no other clothes"`
- 캐릭터 시트를 먼저 만들고 **Read 로 직접 본다**. 레퍼런스 그림체와 다르면 look 문장을 고쳐 다시 만든다. 시트가 정해지면 이후 모든 쪽에 참조 이미지로 붙는다.
- 쪽마다 `cast` 에 나오는 캐릭터 id 만 넣는다 (참조 이미지 수 = 스타일 레퍼런스 + 등장 캐릭터 시트, 최대 14).
- 연속 장면(같은 장소·같은 시간)은 `--prev` 로 앞 쪽 그림을 함께 붙여 빛·장소를 이어 간다.

### 쪽 프롬프트 (`pages[].prompt`, 영어)
`[누가] [무엇을 하며] [어디서] [언제·빛] [감정] [카메라: wide / medium / close-up, 눈높이]` 한두 문장.
- 글 자리는 `box` 에서 자동으로 "그 자리를 비워 둬" 문장이 붙는다. 그래서 box 를 먼저 정하고 그림을 만든다.
- 그림 속 글자 금지 문장은 자동으로 붙는다. 그래도 글자 같은 게 생기면 다시 만든다.
- 펼침면은 가운데(접히는 곳)를 피하라는 문장이 자동으로 붙는다.

### 그림 검수 (쪽마다 Read 로 직접 본다)
다시 만드는 기준 — 하나라도 걸리면 `--force` 로 그 쪽만 재생성 (프롬프트를 고쳐서):
1. 캐릭터 얼굴·옷·색이 시트와 다름 / 손가락·다리 수 이상 / 눈이 무서움
2. 그림 안에 글자·숫자·서명·테두리
3. 글 자리(box)에 얼굴이나 복잡한 것이 있음
4. 중요한 것이 가장자리 8% 안이나 펼침면 가운데에 걸림
5. 레퍼런스 그림체와 재료·선·색이 눈에 띄게 다름
6. 앞뒤 쪽과 계절·시간·장소가 안 맞음
`sb.py check` 가 해상도(dpi)와 잘림 비율도 알려 준다. 4K 로 만들면 300dpi 근처가 나온다.

### 표지 (AI 모드)
- `cover.front_prompt`: 주인공이 크게, 위쪽 1/3 은 제목 자리로 단순하게. `cover.back_prompt`: 작은 장면, 위쪽 절반은 소개글 자리.
- `art/cover.svg` (init 이 만들어 줌) 가 두 그림을 전개도에 앉히고 책등은 색 띠로 칠한다. 책등 색은 표지 그림의 진한 색에서 고르고 `cover.spine.color` 는 그 위에서 읽히는 색 (light/dark).
- 제목 글자는 그림에 넣지 않는다 → `cover.title` 설정(글꼴·크기·색·halo 테두리)으로 얹는다.

## 3. 글자 얹기 (두 모드 공통)
- 쪽의 글은 PDF 에 **진짜 글자**(벡터, 검정 = K100 겹쳐찍기)로 얹힌다. 그림에 글자를 그리지 않는다.
- `box`: `top` `bottom` `top-left` `top-right` `bottom-left` `bottom-right` `left` `right` `center` 또는 `[x, y, w, h]`(재단선 왼쪽 위 기준 mm). 너비만 바꾸려면 `"w": 140`.
- 배경이 어두우면 `"color": "light"`, 복잡하면 `"panel": true` (종이색 반투명 판) 또는 `"halo": "#fff8ea", "halo_w": 0.8` (글자 테두리).
- 글꼴 조합은 config.json `font_sets` — 이야기 분위기로 고른다 (`init --fonts`). 크기 기본 17pt.

## 4. 공통 그림 원칙 (그림책다운 화면)
- 한 쪽에 주인공은 **크게 하나의 행동**. 배경은 주인공보다 덜 진하고 덜 복잡하게.
- 멀리 있는 것은 옅고 푸르게, 가까운 것은 진하게 (공기 원근).
- 장면마다 카메라 거리를 바꾼다 (풍경 → 중간 → 얼굴). 감정이 큰 장면은 클로즈업.
- 빛의 방향과 시간은 장면표대로 이어지게 (아침 → 낮 → 저녁 순서가 뒤집히지 않게).
- 색은 책 전체에 5~7색 팔레트(`book.json palette`)를 정해 두고 쪽마다 그 안에서.

## 5. SVG 모드 (직접 그리기)
- 좌표는 mm. 단쪽 캔버스 `(W+6)×(H+6)`, 펼침면 `(2W+6)×(H+6)`, 재단선은 3mm 안. init 이 쪽마다 빈 SVG 를 만들어 둔다.
- 캐릭터는 `art/characters.svg` 에 **부품(<g id="ch-이름-부품">) → 포즈(<symbol id="ch-이름-포즈">)** 로 한 번만 그리고 모든 쪽에서 `<use>` 한다.
  `sb.py chars <책>` → `out/chars.png` 를 Read 로 보고 고친 다음 쪽을 그린다. 예시: `storybook/books/_sample/art/characters.svg`.
- 공용 재료 `storybook/tools/assets/common-defs.svg` (카탈로그: `sb.py assets`):
  필터 `f-paint`(과슈) `f-water`(수채) `f-wobble`(손그림 선) `f-crayon` `f-glow` `f-shadow` `f-soft/blur`,
  그라데이션 `g-sky-*` `g-glow-*`, 무늬 `p-dots/stripes/check/hatch/stars`, 심볼 `c-tree-round` `c-cloud` … (`color=` 로 색 지정 필수).
- 큰 덩어리(땅·산·하늘 얼룩)는 `filter="url(#f-paint)"` 나 `f-water` 로 감싸고, 캐릭터·소품은 `f-wobble` 또는 그대로.
- 레퍼런스 그림체 흉내: style.json 의 팔레트만 쓰고, 선이 있는 그림체면 `stroke` 색·두께를 정해 모든 덩어리에 같은 선을 준다(예: `stroke="#6b4f3a" stroke-width="0.6"`), 질감이 거칠면 `f-crayon` 을 겹친다.
- 표지 `cover.svg` 는 `{{FX}}` 같은 토큰으로 위치를 잡는다 (책등 두께가 바뀌어도 맞음). 예시: `_sample/art/cover.svg`.
- **필터는 `<use>` 에 직접 걸지 않는다**: `<g filter="url(#f-glow)"><use …/></g>` 처럼 감싼다. `<use filter=…>` 는 심볼 영역에서 잘려 네모 자국이 남는다 (resvg).
- 물 위로 고개 내민 캐릭터: 같은 `<use>` 를 두 번 — 한 번은 `opacity="0.35~0.4"`(물속), 한 번은 `clip-path`(수면 위만). 예: `2026-12-18-straw-island/art/p03.svg`.
- 반복 소품 덩어리(빨대 더미, 숲, 군중)는 책 폴더에 생성 스크립트를 두고 `art/defs-*.svg` 로 심볼을 만든다 — `defs*.svg` 는 자동 주입된다. 예: `2026-12-18-straw-island/gen_straws.py`.
- 글이 물·모래 경계처럼 색이 바뀌는 곳에 걸리면 book.json 에 `"halo": "#fff8ea", "halo_w": 0.9`.
- 덤 쪽(생각해 보아요·작가의 말)도 `art` 를 주면 그림이 깔린다 — 아래 띠 장식 + 작은 캐릭터 정도로 (글은 왼쪽).
- 예시 책 전체: `storybook/books/_sample/` (8쪽, 펼침면·표지·면지 포함).
