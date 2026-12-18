"""글자: 글꼴 등록, 줄바꿈·자동 맞춤, 글 상자 위치, 색(인쇄=CMYK / 미리보기=RGB), 그리기."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from fontTools.ttLib import TTFont as FTFont
from reportlab.lib.colors import CMYKColor, Color
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from .art import hex_to_cmyk, hex_to_rgb
from .spec import PT, fonts_dir

_registered: set[str] = set()


def ensure_font(name: str, cfg: dict) -> str:
    if name in _registered:
        return name
    path = fonts_dir(cfg) / f"{name}.ttf"
    if not path.exists():
        raise SystemExit(f"글꼴이 없습니다: {path.name} (setup.sh 를 실행했는지, 이름이 맞는지 확인)")
    pdfmetrics.registerFont(TTFont(name, str(path)))
    _registered.add(name)
    return name


@lru_cache(maxsize=64)
def _vmetrics(path: str) -> tuple[float, float]:
    """'가' 글리프의 실제 위/아래 (em 비율) → 시각적으로 가운데 맞추기용."""
    f = FTFont(path, lazy=True)
    upm = f["head"].unitsPerEm
    gname = f.getBestCmap().get(0xAC00)
    gs = f.getGlyphSet()
    try:
        from fontTools.pens.boundsPen import BoundsPen
        bp = BoundsPen(gs)
        gs[gname].draw(bp)
        _, ymin, _, ymax = bp.bounds
        return ymax / upm, ymin / upm
    except Exception:  # noqa: BLE001
        return 0.8, -0.08


def vmetrics(name: str, cfg: dict) -> tuple[float, float]:
    return _vmetrics(str(fonts_dir(cfg) / f"{name}.ttf"))


def scaled_size(name: str, size: float, cfg: dict) -> float:
    return size * float(cfg.get("font_scale", {}).get(name, 1.0))


# ---------------------------------------------------------------- 색
def make_color(spec, mode: str, cfg: dict):
    """spec: 'dark' | 'light' | '#hex'. 인쇄용 dark = K100 (겹쳐찍기)."""
    t = cfg["text"]
    if spec in (None, "", "dark"):
        if mode == "print":
            return CMYKColor(0, 0, 0, 1), True
        r, g, b = hex_to_rgb(t["dark_rgb"])
        return Color(r / 255, g / 255, b / 255), False
    if spec == "light" or str(spec).lower() in ("#fff", "#ffffff", "white"):
        return (CMYKColor(0, 0, 0, 0), False) if mode == "print" else (Color(1, 1, 1), False)
    if mode == "print":
        c, m, y, k = hex_to_cmyk(spec, cfg)
        return CMYKColor(c, m, y, k), False
    r, g, b = hex_to_rgb(spec)
    return Color(r / 255, g / 255, b / 255), False


# ---------------------------------------------------------------- 줄바꿈
def wrap(text: str, font: str, size: float, width_pt: float) -> list[str | None]:
    """\\n 은 강제 줄바꿈, 빈 줄은 None(문단 간격). 어절 단위로 넘치면 줄바꿈."""
    out: list[str | None] = []
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        if not line:
            out.append(None)
            continue
        words, cur = line.split(), ""
        for w in words:
            trial = f"{cur} {w}" if cur else w
            if pdfmetrics.stringWidth(trial, font, size) <= width_pt or not cur:
                cur = trial
            else:
                out.append(cur)
                cur = w
            # 한 어절이 너무 길면 글자 단위로 자른다
            while pdfmetrics.stringWidth(cur, font, size) > width_pt and len(cur) > 1:
                cut = len(cur)
                while cut > 1 and pdfmetrics.stringWidth(cur[:cut], font, size) > width_pt:
                    cut -= 1
                out.append(cur[:cut])
                cur = cur[cut:]
        out.append(cur)
        # 마지막 줄에 한 어절만 남으면(과부) 앞 줄에서 한 어절 내려 보낸다
        if len(out) >= 2 and out[-1] and out[-2] and " " not in out[-1] and out[-2].count(" ") >= 2:
            prev = out[-2].rsplit(" ", 1)
            cand = f"{prev[1]} {out[-1]}"
            if pdfmetrics.stringWidth(cand, font, size) <= width_pt:
                out[-2], out[-1] = prev[0], cand
    while out and out[-1] is None:
        out.pop()
    return out


@dataclass
class TextBlock:
    lines: list
    font: str
    size: float
    leading: float  # pt
    x: float        # mm, 트림 좌표 (상자 왼쪽)
    w: float        # mm
    top: float      # mm, 첫 줄 글자 윗선
    height: float   # mm
    align: str
    color: object = None
    overprint: bool = False
    halo: object = None
    halo_w: float = 0.0
    tracking: float = 0.0
    warnings: list = field(default_factory=list)
    top_em: float = 0.8

    def line_width(self, s: str) -> float:
        n = max(len(s) - 1, 0)
        return pdfmetrics.stringWidth(s, self.font, self.size) + n * self.tracking

    def bbox_mm(self) -> tuple[float, float, float, float]:
        widths = [self.line_width(s) / PT for s in self.lines if s]
        lw = max(widths) if widths else 0
        if self.align == "center":
            x0 = self.x + (self.w - lw) / 2
        elif self.align == "right":
            x0 = self.x + self.w - lw
        else:
            x0 = self.x
        return x0, self.top, lw, self.height


def resolve_box(spec, W: float, H: float, side: str | None, safe: float, gutter: float,
                groove_side: str | None = None, groove: float = 0.0):
    """글 상자 → (x, y_anchor, w, h|None, valign, 기본 정렬). 좌표는 트림 왼쪽 위 기준 mm.
    side: 'R'(홀수쪽, 제본은 왼쪽) / 'L'(짝수쪽, 제본은 오른쪽) / None.
    groove_side: 표지의 홈 쪽('left'|'right')."""
    ml = safe + (gutter if side == "R" else 0) + (groove if groove_side == "left" else 0)
    mr = safe + (gutter if side == "L" else 0) + (groove if groove_side == "right" else 0)
    mt = mb = safe
    iw = W - ml - mr
    if isinstance(spec, (list, tuple)):
        x, y, w = spec[0], spec[1], spec[2]
        h = spec[3] if len(spec) > 3 else None
        return x, y, w, h, "top", "left"
    name = spec or "top"
    half = iw * 0.5
    side_w = iw * 0.44
    presets = {
        "top": (ml, mt, iw, None, "top", "center"),
        "bottom": (ml, H - mb, iw, None, "bottom", "center"),
        "top-left": (ml, mt, half, None, "top", "left"),
        "top-right": (W - mr - half, mt, half, None, "top", "left"),
        "bottom-left": (ml, H - mb, half, None, "bottom", "left"),
        "bottom-right": (W - mr - half, H - mb, half, None, "bottom", "left"),
        "left": (ml, H / 2, side_w, None, "middle", "left"),
        "right": (W - mr - side_w, H / 2, side_w, None, "middle", "left"),
        "center": (ml + iw * 0.12, H / 2, iw * 0.76, None, "middle", "center"),
    }
    if name not in presets:
        raise SystemExit(f"알 수 없는 글 상자 '{name}'. 사용 가능: {', '.join(presets)} 또는 [x,y,w,h]")
    return presets[name]


def layout(text: str, *, font: str, size: float, box, W: float, H: float, side, cfg: dict, mode: str,
           align: str | None = None, valign: str | None = None, leading: float | None = None,
           w: float | None = None, color=None, halo=None, halo_w: float = 0.0, tracking: float = 0.0,
           min_size: float | None = None, groove_side=None, groove: float = 0.0, safe=None) -> TextBlock:
    ensure_font(font, cfg)
    t = cfg["text"]
    safe = cfg["print"]["safe_mm"] if safe is None else safe
    x, ya, bw, bh, va, al = resolve_box(box, W, H, side, safe, cfg["print"]["gutter_mm"], groove_side, groove)
    if w and isinstance(box, str):  # 프리셋 너비만 바꾸기
        if box.endswith("right"):
            x = x + bw - w
        elif box in ("top", "bottom", "center"):
            x = x + (bw - w) / 2
        bw = w
    align = align or al
    valign = valign or va
    lead_f = leading or t["leading"]
    size0 = scaled_size(font, size, cfg)
    min_sz = scaled_size(font, min_size if min_size else t["min_size_pt"], cfg)
    top_em, bot_em = vmetrics(font, cfg)
    n_manual = sum(1 for s in text.split("\n") if s.strip())
    sz = size0
    while True:
        lines = wrap(text, font, sz, bw * PT - 0.5)
        lead = sz * lead_f
        n_text = sum(1 for s in lines if s is not None)
        n_gap = sum(1 for s in lines if s is None)
        height = ((top_em - bot_em) * sz + max(n_text - 1, 0) * lead + n_gap * lead * 0.55) / PT
        over_h = bh is not None and height > bh + 0.01
        rewrapped = n_text > n_manual
        if over_h and sz > min_sz:
            sz = round(sz - 0.5, 2)
            continue
        if rewrapped and not over_h and sz > max(min_sz, size0 * 0.88):
            sz = round(sz - 0.5, 2)
            continue
        break
    warnings = []
    if over_h:
        warnings.append(f"글이 상자 높이를 넘음 ({height:.1f}mm > {bh}mm)")
    if rewrapped:
        warnings.append("직접 넣은 줄바꿈이 상자 폭에서 다시 쪼개짐 → 줄을 짧게 하거나 상자를 넓히기")
    if sz < size0:
        warnings.append(f"글자 크기 자동 축소 {size0:.1f}→{sz:.1f}pt")
    if valign == "top":
        top_mm = ya
    elif valign == "bottom":
        top_mm = ya - height if bh is None else ya + bh - height
    else:
        top_mm = ya - height / 2 if bh is None else ya + (bh - height) / 2
    col, op = make_color(color, mode, cfg)
    hc = make_color(halo, mode, cfg)[0] if halo else None
    blk = TextBlock(lines=lines, font=font, size=sz, leading=sz * lead_f, x=x, w=bw, top=top_mm,
                    height=height, align=align, color=col, overprint=op, halo=hc, halo_w=halo_w,
                    tracking=tracking, warnings=warnings, top_em=top_em)
    x0, y0, lw, lh = blk.bbox_mm()
    if x0 < 3 or y0 < 3 or x0 + lw > W - 3 or y0 + lh > H - 3:
        blk.warnings.append("글이 재단선 3mm 안쪽을 벗어남")
    return blk


def draw_block(c, blk: TextBlock, origin_x_pt: float, origin_y_pt: float, trim_h_mm: float) -> None:
    """origin = 트림 왼쪽 아래 모서리의 페이지 좌표(pt)."""
    y = origin_y_pt + (trim_h_mm - blk.top) * PT - blk.top_em * blk.size
    for s in blk.lines:
        if s is None:
            y -= blk.leading * 0.55
            continue
        lw = blk.line_width(s)
        if blk.align == "center":
            x = origin_x_pt + blk.x * PT + (blk.w * PT - lw) / 2
        elif blk.align == "right":
            x = origin_x_pt + (blk.x + blk.w) * PT - lw
        else:
            x = origin_x_pt + blk.x * PT
        _draw_line(c, blk, s, x, y)
        y -= blk.leading


def _draw_line(c, blk: TextBlock, s: str, x: float, y: float) -> None:
    if blk.halo is not None and blk.halo_w > 0:
        t = c.beginText(x, y)
        t.setFont(blk.font, blk.size)
        t.setCharSpace(blk.tracking)
        t.setTextRenderMode(1)
        c.saveState()
        c.setStrokeColor(blk.halo)
        c.setLineWidth(blk.halo_w * PT * 2)
        c.setLineJoin(1)
        c.setLineCap(1)
        t.textLine(s)
        c.drawText(t)
        c.restoreState()
    c.saveState()
    if blk.overprint:
        c.setFillOverprint(True)
    c.setFillColor(blk.color)
    t = c.beginText(x, y)
    t.setFont(blk.font, blk.size)
    t.setCharSpace(blk.tracking)
    t.textLine(s)
    c.drawText(t)
    c.restoreState()
