#!/usr/bin/env bash
# 동화책 제작 도구 설치 (세션마다 한 번, 여러 번 실행해도 안전).
#   bash storybook/tools/setup.sh
# 설치하는 것
#   - resvg (GitHub linebender/resvg 릴리스 바이너리)  : SVG 그림 → 300dpi PNG
#   - ghostscript, qpdf (apt)                        : PDF 점검·미리보기
#   - colord-data (apt)                               : FOGRA39 CMYK ICC 프로파일 (오프셋 코팅지 표준)
#   - pikepdf, fonttools, reportlab, pillow (pip)     : PDF 조립·박스 설정·폰트 검사
#   - 한글 OFL 폰트 (GitHub google/fonts)             : 본문·제목·손글씨 (상업 출판·임베드 가능)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BIN="$HERE/bin"; FONTS="$HERE/fonts"
RESVG_VER="${RESVG_VER:-v0.51.0}"
mkdir -p "$BIN" "$FONTS"

# 1) apt
need_apt=()
command -v gs   >/dev/null || need_apt+=(ghostscript)
command -v qpdf >/dev/null || need_apt+=(qpdf)
[ -f /usr/share/color/icc/colord/FOGRA39L_coated.icc ] || need_apt+=(colord-data)
if [ ${#need_apt[@]} -gt 0 ]; then
  echo "[apt] ${need_apt[*]}"
  (apt-get update -qq || true) >/dev/null 2>&1
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${need_apt[@]}" >/dev/null
fi

# 2) pip
python3 - <<'PY' || pip install -q pikepdf fonttools reportlab pillow 2>&1 | grep -v "WARNING: Running pip" || true
import pikepdf, fontTools, reportlab, PIL
PY

# 3) resvg
if [ ! -x "$BIN/resvg" ]; then
  echo "[resvg] $RESVG_VER"
  tmp="$(mktemp -d)"
  for i in 1 2 3 4; do
    curl -fsSL -o "$tmp/resvg.tar.gz" "https://github.com/linebender/resvg/releases/download/$RESVG_VER/resvg-linux-x86_64.tar.gz" && break
    sleep $((i * 2))
  done
  tar -xzf "$tmp/resvg.tar.gz" -C "$tmp"
  install -m 755 "$tmp/resvg" "$BIN/resvg"
  rm -rf "$tmp"
fi

# 4) fonts (google/fonts, OFL)
GF="https://raw.githubusercontent.com/google/fonts/main/ofl"
FONT_LIST=(
  jua/Jua-Regular.ttf
  gowundodum/GowunDodum-Regular.ttf
  gowunbatang/GowunBatang-Regular.ttf
  gowunbatang/GowunBatang-Bold.ttf
  gaegu/Gaegu-Regular.ttf
  gaegu/Gaegu-Bold.ttf
  himelody/HiMelody-Regular.ttf
  gamjaflower/GamjaFlower-Regular.ttf
  poorstory/PoorStory-Regular.ttf
  cutefont/CuteFont-Regular.ttf
  dongle/Dongle-Regular.ttf
  dongle/Dongle-Bold.ttf
  dohyeon/DoHyeon-Regular.ttf
  yeonsung/YeonSung-Regular.ttf
  blackhansans/BlackHanSans-Regular.ttf
  sunflower/Sunflower-Medium.ttf
  sunflower/Sunflower-Bold.ttf
  nanumpenscript/NanumPenScript-Regular.ttf
  nanumbrushscript/NanumBrushScript-Regular.ttf
  nanumgothic/NanumGothic-Regular.ttf
  nanumgothic/NanumGothic-Bold.ttf
  nanummyeongjo/NanumMyeongjo-Regular.ttf
  nanummyeongjo/NanumMyeongjo-Bold.ttf
  singleday/SingleDay-Regular.ttf
  songmyung/SongMyung-Regular.ttf
  stylish/Stylish-Regular.ttf
  bagelfatone/BagelFatOne-Regular.ttf
  gasoekone/GasoekOne-Regular.ttf
  kiranghaerang/KirangHaerang-Regular.ttf
  gothica1/GothicA1-Regular.ttf
  gothica1/GothicA1-Bold.ttf
)
miss=0
for f in "${FONT_LIST[@]}"; do
  name="$(basename "$f")"
  [ -s "$FONTS/$name" ] && continue
  curl -fsSL --retry 3 -o "$FONTS/$name" "$GF/$f" || { echo "[font] 실패: $f"; rm -f "$FONTS/$name"; miss=1; }
done
[ -s "$FONTS/OFL.txt" ] || curl -fsSL -o "$FONTS/OFL.txt" "$GF/jua/OFL.txt" || true

echo "[ok] resvg: $("$BIN/resvg" --version 2>/dev/null || echo '?') · fonts: $(ls "$FONTS"/*.ttf 2>/dev/null | wc -l)개 · gs: $(gs --version)"
exit $miss
