"""설정·책 데이터·치수 계산 (판형, 페이지 배치, 책등, 양장 전개도, SVG 토큰)."""
from __future__ import annotations

import ast
import json
import math
import operator
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
SB = ROOT / "storybook"
TOOLS = SB / "tools"
BOOKS = SB / "books"
ASSETS = TOOLS / "assets"
PT = 72 / 25.4  # 1mm = 2.8346pt


def today() -> str:
    return datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")


def load_config() -> dict:
    return json.loads((SB / "config.json").read_text(encoding="utf-8"))


def fonts_dir(cfg: dict) -> Path:
    return ROOT / cfg["fonts_dir"]


# ---------------------------------------------------------------- 책
class Book:
    def __init__(self, path: str | Path):
        p = Path(path)
        if not p.is_absolute() and not p.exists():
            p = BOOKS / p
        self.dir = p.resolve()
        if not (self.dir / "book.json").exists():
            raise SystemExit(f"book.json 이 없습니다: {self.dir}")
        self.data = json.loads((self.dir / "book.json").read_text(encoding="utf-8"))
        self.cfg = load_config()
        self.out = self.dir / "out"
        self.art = self.dir / "art"

    # 기본 치수 (mm)
    @property
    def W(self) -> float:
        return float(self.data["trim"]["w"])

    @property
    def H(self) -> float:
        return float(self.data["trim"]["h"])

    @property
    def B(self) -> float:
        return float(self.cfg["print"]["bleed_mm"])

    @property
    def dpi(self) -> int:
        return int(self.cfg["print"]["dpi"])

    def credit(self, key: str, default: str = "") -> str:
        v = self.data.get(key)
        if v in (None, ""):
            v = self.cfg["credit"].get(key, default)
        return v or default

    def save(self) -> None:
        (self.dir / "book.json").write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    # ------------------------------------------------------------ 페이지 배치
    def physical_pages(self) -> list[dict]:
        """book.json pages → 실제 쪽 목록. 1쪽은 오른쪽(홀수=R), 짝수=L(왼쪽)."""
        phys, n = [], 0
        for i, p in enumerate(self.data["pages"]):
            if p.get("kind") == "spread":
                for half in (0, 1):
                    n += 1
                    phys.append({"no": n, "entry": i, "half": half, "side": "R" if n % 2 else "L"})
            else:
                n += 1
                phys.append({"no": n, "entry": i, "half": None, "side": "R" if n % 2 else "L"})
        return phys

    def page_count(self) -> int:
        return len(self.physical_pages())

    def spine(self) -> tuple[float, float]:
        cfg = self.cfg
        paper = cfg["papers"][self.data.get("paper") or cfg["default_paper"]]
        block = self.page_count() / 2 * paper["caliper_mm"] + cfg["endpaper"]["leaves"] * cfg["endpaper"]["caliper_mm"]
        hc = cfg["hardcover"]
        s = block + 2 * hc["board_mm"] + hc["spine_extra_mm"]
        return math.ceil(s * 2) / 2, block

    def cover_geom(self) -> dict:
        hc = self.cfg["hardcover"]
        W, H = self.W, self.H
        S, _ = self.spine()
        ti, sq, j = hc["turn_in_mm"], hc["square_mm"], hc["joint_mm"]
        BW, BH = W + sq, H + 2 * sq
        BX = ti
        SX = ti + BW + j
        FX = SX + S + j
        CW = FX + BW + ti
        CH = BH + 2 * ti
        return {
            "CW": CW, "CH": CH, "BW": BW, "BH": BH, "BX": BX, "SX": SX, "SW": S, "FX": FX,
            "TY": ti, "TI": ti, "J": j, "SQ": sq,
            "FCX": FX + BW / 2, "BCX": BX + BW / 2, "SCX": SX + S / 2, "CY": CH / 2,
            "GROOVE": hc["groove_warn_mm"],
        }

    def page_tokens(self, spread: bool = False) -> dict:
        W, H, B = self.W, self.H, self.B
        t = {"W": W, "H": H, "B": B, "PH": H + 2 * B, "CY": B + H / 2}
        if spread:
            t.update({"PW": 2 * W + 2 * B, "FOLD": B + W, "CX": B + W, "W2": 2 * W})
        else:
            t.update({"PW": W + 2 * B, "CX": B + W / 2})
        return t

    def endpaper_tokens(self) -> dict:
        return self.page_tokens(spread=True)


# ---------------------------------------------------------------- 토큰 {{식}}
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def _eval(node, names):
    if isinstance(node, ast.Expression):
        return _eval(node.body, names)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in names:
            raise KeyError(node.id)
        return names[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left, names), _eval(node.right, names))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand, names))
    raise ValueError("허용되지 않는 식")


def fmt(v: float) -> str:
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def substitute_tokens(text: str, names: dict, where: str = "") -> str:
    def rep(m):
        expr = m.group(1).strip()
        try:
            return fmt(float(_eval(ast.parse(expr, mode="eval"), names)))
        except Exception as e:  # noqa: BLE001
            raise SystemExit(f"{where}: 토큰 {{{{{expr}}}}} 계산 실패 ({e}). 사용 가능: {', '.join(sorted(names))}")
    return re.sub(r"\{\{([^{}]+)\}\}", rep, text)


# ---------------------------------------------------------------- 판형 고르기
def recent_sizes(n: int) -> list[tuple[int, int]]:
    items = []
    for bj in BOOKS.glob("*/book.json"):
        if bj.parent.name.startswith("_"):
            continue
        try:
            d = json.loads(bj.read_text(encoding="utf-8"))
            items.append((d.get("date", ""), (int(d["trim"]["w"]), int(d["trim"]["h"]))))
        except Exception:  # noqa: BLE001
            continue
    items.sort(reverse=True)
    return [s for _, s in items[:n]]


def slugify(title: str) -> str:
    s = re.sub(r"[^\w가-힣\s-]", "", title).strip()
    s = re.sub(r"\s+", "-", s)
    return s[:40] or "book"
