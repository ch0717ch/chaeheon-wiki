"""PDF 조립: 본문(쪽별·도련 3mm) / 양장 싸바리 표지 / 면지 → 인쇄용 CMYK, 그리고 펼침면 미리보기(RGB)."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.colors import CMYKColor, Color
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from . import typeset as ts
from .art import hex_to_rgb, mm2px, render_art, render_many, to_cmyk
from .spec import PT, Book

PAPER_RGB = "#f6f1e7"  # 미리보기에서 빈 면 색


class Builder:
    def __init__(self, book: Book):
        self.book = book
        self.cfg = book.cfg
        self.d = book.data
        self.W, self.H, self.B = book.W, book.H, book.B
        self.phys = book.physical_pages()
        self.warnings: list[str] = []
        self.cache = book.out / "cache"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.page_imgs: dict[int, tuple[Path, Path]] = {}  # no → (print jpg, preview jpg)
        self.cover_imgs: tuple[Path, Path] | None = None
        self.endpaper_imgs: list[tuple[Path, Path]] = []

    # ------------------------------------------------------------ 공통
    def font(self, role: str) -> str:
        fonts = self.d.get("fonts", {})
        return fonts.get(role, role)

    def warn(self, where: str, msgs) -> None:
        for m in msgs:
            self.warnings.append(f"{where}: {m}")

    # ------------------------------------------------------------ 그림 렌더
    def render_all(self) -> None:
        b = self.book
        jobs, seen = [], set()
        for ph in self.phys:
            e = self.d["pages"][ph["entry"]]
            art = e.get("art")
            if not art or art in seen:
                continue
            seen.add(art)
            if e.get("kind") == "spread":
                jobs.append((b, art, b.page_tokens(True), 2 * self.W + 2 * self.B, self.H + 2 * self.B))
            else:
                jobs.append((b, art, b.page_tokens(False), self.W + 2 * self.B, self.H + 2 * self.B))
        cov = self.d.get("cover", {})
        if cov.get("art"):
            g = b.cover_geom()
            jobs.append((b, cov["art"], g, g["CW"], g["CH"]))
        ep = self.d.get("endpaper", {})
        for key in ("art", "back_art"):
            if ep.get(key):
                jobs.append((b, ep[key], b.endpaper_tokens(), 2 * self.W + 2 * self.B, self.H + 2 * self.B))
        render_many(jobs)

    def _art_png(self, name: str, spread: bool, focus=(0.5, 0.5)) -> Path:
        b = self.book
        w = (2 * self.W if spread else self.W) + 2 * self.B
        return render_art(b, name, b.page_tokens(spread), w, self.H + 2 * self.B, focus=tuple(focus))

    # ------------------------------------------------------------ 쪽 이미지
    def page_image(self, ph: dict) -> Image.Image:
        e = self.d["pages"][ph["entry"]]
        dpi = self.book.dpi
        pw, phh = mm2px(self.W + 2 * self.B, dpi), mm2px(self.H + 2 * self.B, dpi)
        if not e.get("art"):
            return Image.new("RGB", (pw, phh), hex_to_rgb(e.get("bg", "#ffffff")))
        if e.get("kind") == "spread":
            full = Image.open(self._art_png(e["art"], True, e.get("focus", (0.5, 0.5)))).convert("RGB")
            x0 = 0 if ph["half"] == 0 else mm2px(self.W, dpi)
            return full.crop((x0, 0, x0 + pw, phh))
        img = Image.open(self._art_png(e["art"], False, e.get("focus", (0.5, 0.5)))).convert("RGB")
        if img.size != (pw, phh):
            img = img.resize((pw, phh), Image.LANCZOS)
        return img

    # ------------------------------------------------------------ 글 사양
    def text_specs(self, ph: dict) -> list[dict]:
        e = self.d["pages"][ph["entry"]]
        kind = e.get("kind", "story")
        specs: list[dict] = []
        if "texts" in e:
            specs = [dict(t) for t in e["texts"]]
        elif e.get("text"):
            keys = ("text", "box", "w", "align", "valign", "size", "font", "color", "halo", "halo_w",
                    "leading", "tracking", "panel", "page")
            specs = [{k: e[k] for k in keys if k in e}]
        d = self.d
        if kind == "title":
            t = {"text": d["title"], "font": "title", "size": 40, "box": "top", "align": "center"}
            t.update(e.get("title", {}))
            specs.insert(0, t)
            if d.get("subtitle"):
                st = {"text": d["subtitle"], "font": "accent", "size": 16, "box": "top", "align": "center"}
                st.update(e.get("subtitle", {}))
                specs.insert(1, st)
            by = {"text": self.byline(), "font": "body", "size": 14, "box": "bottom", "align": "center"}
            by.update(e.get("byline", {}))
            specs.append(by)
        elif kind == "end" and not specs:
            specs = [{"text": "끝", "font": "title", "size": 30, "box": "center", "align": "center"}]
        elif kind == "colophon":
            specs.append({"text": self.colophon_text(), "font": e.get("font", "GothicA1-Regular"), "size": 8.6,
                          "box": e.get("box", "bottom-left"), "w": e.get("w", (self.W - 2 * 12) * 0.78),
                          "leading": 1.6, "align": "left", "color": e.get("color", "dark"), "min_size": 7})
        elif kind in ("think", "author_note", "dedication") and e.get("heading"):
            specs.insert(0, {"text": e["heading"], "font": "title", "size": 22,
                             "box": e.get("heading_box", "top-left"), "align": "left",
                             "color": e.get("heading_color", e.get("color"))})
        if kind == "spread":
            specs = [s for s in specs if int(s.get("page", 0)) == ph["half"]]
        return specs

    def byline(self) -> str:
        a, i = self.book.credit("author"), self.book.credit("illustrator")
        if a and i and a != i:
            return f"글 {a} · 그림 {i}"
        return f"글·그림 {a or i}"

    def colophon_text(self) -> str:
        b, d = self.book, self.d
        date = datetime.strptime(d.get("date"), "%Y-%m-%d")
        lines = [d["title"] + (f" — {d['subtitle']}" if d.get("subtitle") else ""), ""]
        lines.append(self.byline())
        lines.append(f"초판 1쇄 펴낸날 {date.year}년 {date.month}월 {date.day}일")
        for key, label in (("publisher", "펴낸곳"), ("publisher_reg", "출판등록"),
                           ("publisher_address", "주소"), ("publisher_phone", "전화")):
            v = b.credit(key)
            if v:
                lines.append(f"{label} {v}")
        # 펴낸곳·유통처·정가·ISBN 은 비어 있어도 자리를 남긴다 (RULES 3: 판권지 필수 슬롯)
        if not b.credit("publisher"):
            lines.append("펴낸곳 ________")
        lines.append(f"유통처 {b.credit('distributor') or '________'}")
        lines.append(f"판형 {self.W:g}×{self.H:g}mm · 양장 · {b.page_count()}쪽")
        lines.append(f"값 {b.credit('price') or '______원'}")
        isbn = d.get("isbn")
        lines.append(f"ISBN {isbn}" + (f" {d['isbn_addon']}" if d.get("isbn_addon") else "") if isbn
                     else "ISBN 979-11-______-__-_ (발급 후 기입)")
        ai = d.get("ai_notice", b.credit("ai_notice"))
        if ai:
            lines += ["", ai]
        lines += ["", f"© {date.year} {b.credit('copyright_holder') or b.credit('author')}",
                  "이 책의 글과 그림은 저작권법에 따라 보호받는 저작물이므로",
                  "무단 전재와 복제를 금합니다. 잘못된 책은 구입하신 곳에서 바꾸어 드립니다."]
        kc = self.kc_lines(date)
        if kc:
            lines += [""] + kc
        return "\n".join(lines)

    def kc_lines(self, date) -> list[str]:
        kc = self.cfg.get("kc", {})
        if not kc.get("manufacturer"):
            return []
        out = ["어린이제품 안전특별법에 의한 표시사항",
               f"제품명 도서 · 제조자명 {kc['manufacturer']} · 제조국 {kc.get('country', '대한민국')}"]
        if kc.get("phone") or kc.get("address"):
            out.append(" · ".join(x for x in (f"전화 {kc['phone']}" if kc.get("phone") else "",
                                             f"주소 {kc['address']}" if kc.get("address") else "") if x))
        out.append(f"제조년월 {date.year}년 {date.month}월 · 사용연령 {kc.get('age', '3세 이상')}")
        if kc.get("caution"):
            out.append(f"주의 {kc['caution']}")
        return out

    def layout_specs(self, specs: list[dict], W: float, H: float, side, mode: str, where: str,
                     groove_side=None, groove: float = 0.0) -> list[tuple[ts.TextBlock, dict]]:
        out = []
        tcfg = self.cfg["text"]
        txt_defaults = self.d.get("text", {})
        for s in specs:
            if not s.get("text"):
                continue
            font = self.font(s.get("font", "body"))
            size = s.get("size", txt_defaults.get("size", tcfg["size_pt"]))
            blk = ts.layout(
                s["text"], font=font, size=size, box=s.get("box", "top"), W=W, H=H, side=side,
                cfg=self.cfg, mode=mode, align=s.get("align"), valign=s.get("valign"),
                leading=s.get("leading", txt_defaults.get("leading")), w=s.get("w"),
                color=s.get("color", txt_defaults.get("color", "dark")), halo=s.get("halo"),
                halo_w=float(s.get("halo_w", 0.9 if s.get("halo") else 0)), tracking=float(s.get("tracking", 0)),
                min_size=s.get("min_size"), groove_side=groove_side, groove=groove, safe=s.get("safe"))
            if mode == "print":
                self.warn(where, blk.warnings)
            out.append((blk, s))
        return out

    # ------------------------------------------------------------ 패널(글 배경)
    def composite_panels(self, img: Image.Image, blocks, offset_mm: tuple[float, float]) -> Image.Image:
        dpi = self.book.dpi
        panels = [(b, s["panel"]) for b, s in blocks if s.get("panel")]
        if not panels:
            return img
        tcfg = self.cfg["text"]
        img = img.convert("RGBA")
        for blk, p in panels:
            p = p if isinstance(p, dict) else {}
            pad_x, pad_y = p.get("pad", [6, 4.5]) if isinstance(p.get("pad"), list) else (p.get("pad", 6), p.get("pad", 6) * 0.75)
            x0, y0, lw, lh = blk.bbox_mm()
            if p.get("full_width"):
                x0, lw = blk.x, blk.w
            rect = [mm2px(offset_mm[0] + x0 - pad_x, dpi), mm2px(offset_mm[1] + y0 - pad_y, dpi),
                    mm2px(offset_mm[0] + x0 + lw + pad_x, dpi), mm2px(offset_mm[1] + y0 + lh + pad_y, dpi)]
            r = mm2px(p.get("radius", 7), dpi)
            col = hex_to_rgb(p.get("color", tcfg["panel_rgb"]))
            op = float(p.get("opacity", tcfg["panel_opacity"]))
            mask = Image.new("L", img.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle(rect, radius=r, fill=int(255 * op))
            feather = mm2px(p.get("feather", 1.2), dpi)
            if feather > 0:
                mask = mask.filter(ImageFilter.GaussianBlur(feather))
            layer = Image.new("RGBA", img.size, col + (0,))
            layer.putalpha(mask)
            img = Image.alpha_composite(img, layer)
        return img.convert("RGB")

    # ------------------------------------------------------------ 이미지 저장 (인쇄용/미리보기)
    def save_pair(self, img: Image.Image, stem: str) -> tuple[Path, Path]:
        q = int(self.cfg["print"]["jpeg_quality"])
        pj = self.cache / f"{stem}.cmyk.jpg"
        to_cmyk(img, self.cfg).save(pj, quality=q, subsampling=0, dpi=(self.book.dpi,) * 2)
        scale = self.cfg["print"]["preview_dpi"] / self.book.dpi
        small = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
        vj = self.cache / f"{stem}.prev.jpg"
        small.save(vj, quality=82)
        return pj, vj

    # ------------------------------------------------------------ 본문 한 쪽 그리기
    def prepare_pages(self) -> None:
        for ph in self.phys:
            specs = self.text_specs(ph)
            blocks = self.layout_specs(specs, self.W, self.H, ph["side"], "preview", f"{ph['no']}쪽")
            img = self.page_image(ph)
            img = self.composite_panels(img, blocks, (self.B, self.B))
            self.page_imgs[ph["no"]] = self.save_pair(img, f"page{ph['no']:02d}")

    def draw_page(self, c, ph: dict, mode: str, ox: float, oy: float) -> None:
        """ox, oy = 이 쪽(도련 포함) 왼쪽 아래의 pt 좌표."""
        pw, phh = (self.W + 2 * self.B) * PT, (self.H + 2 * self.B) * PT
        pj, vj = self.page_imgs[ph["no"]]
        c.drawImage(str(pj if mode == "print" else vj), ox, oy, pw, phh)
        specs = self.text_specs(ph)
        for blk, _ in self.layout_specs(specs, self.W, self.H, ph["side"], mode, f"{ph['no']}쪽"):
            ts.draw_block(c, blk, ox + self.B * PT, oy + self.B * PT, self.H)

    # ------------------------------------------------------------ 표지
    def cover_specs(self) -> dict:
        cov = self.d.get("cover", {})
        front = []
        if cov.get("title", {}) is not None:
            t = {"text": self.d["title"], "font": "title", "size": 44, "box": "top", "align": "center"}
            t.update(cov.get("title", {}))
            front.append(t)
        if self.d.get("subtitle") and cov.get("subtitle", {}) is not None:
            st = {"text": self.d["subtitle"], "font": "accent", "size": 16, "box": "top", "align": "center"}
            st.update(cov.get("subtitle", {}))
            front.append(st)
        if cov.get("byline", {}) is not None:
            by = {"text": self.byline(), "font": "body", "size": 14, "box": "bottom", "align": "center"}
            by.update(cov.get("byline", {}))
            front.append(by)
        back = []
        if cov.get("back", {}).get("text"):
            bk = {"font": "body", "size": 12.5, "box": "top", "align": "center", "leading": 1.7}
            bk.update(cov["back"])
            back.append(bk)
        back += [dict(x) for x in cov.get("back_texts", [])]
        return {"front": front, "back": back}

    def cover_blocks(self, mode: str):
        g = self.book.cover_geom()
        sp = self.cover_specs()
        groove = g["GROOVE"] - g["J"]
        fb = self.layout_specs(sp["front"], g["BW"], g["BH"], None, mode, "앞표지", "left", groove)
        bb = self.layout_specs(sp["back"], g["BW"], g["BH"], None, mode, "뒤표지", "right", groove)
        return g, fb, bb

    def prepare_cover(self) -> None:
        cov = self.d.get("cover", {})
        g, fb, bb = self.cover_blocks("preview")
        if cov.get("art"):
            img = Image.open(render_art(self.book, cov["art"], g, g["CW"], g["CH"])).convert("RGB")
        else:
            img = Image.new("RGB", (mm2px(g["CW"], self.book.dpi), mm2px(g["CH"], self.book.dpi)),
                            hex_to_rgb(cov.get("bg", "#f2e6cf")))
        img = self.composite_panels(img, fb, (g["FX"], g["TY"]))
        img = self.composite_panels(img, bb, (g["BX"], g["TY"]))
        self.cover_imgs = self.save_pair(img, "cover")

    def draw_cover(self, c, mode: str, ox: float, oy: float) -> None:
        g, fb, bb = self.cover_blocks(mode)
        pj, vj = self.cover_imgs
        c.drawImage(str(pj if mode == "print" else vj), ox, oy, g["CW"] * PT, g["CH"] * PT)
        base_y = oy + (g["CH"] - g["TY"] - g["BH"]) * PT
        for blk, _ in fb:
            ts.draw_block(c, blk, ox + g["FX"] * PT, base_y, g["BH"])
        for blk, _ in bb:
            ts.draw_block(c, blk, ox + g["BX"] * PT, base_y, g["BH"])
        self.draw_spine(c, mode, ox, oy, g)
        self.draw_back_extras(c, mode, ox, oy, g)

    def draw_spine(self, c, mode: str, ox: float, oy: float, g: dict) -> None:
        cov = self.d.get("cover", {})
        sp = cov.get("spine", {})
        S = g["SW"]
        if sp is None or S < self.cfg["hardcover"]["min_spine_text_mm"]:
            if mode == "print" and S < self.cfg["hardcover"]["min_spine_text_mm"]:
                self.warnings.append(f"책등 {S}mm — 너무 얇아 책등 글자를 넣지 않음")
            return
        color, op = ts.make_color(sp.get("color", "dark"), mode, self.cfg)
        tfont = ts.ensure_font(self.font(sp.get("font", "title")), self.cfg)
        bfont = ts.ensure_font(self.font(sp.get("byline_font", "body")), self.cfg)
        top_em, bot_em = ts.vmetrics(tfont, self.cfg)
        size = sp.get("size") or min(15.0, S * 0.56 * PT / max(top_em - bot_em, 0.5))
        size = ts.scaled_size(tfont, size, self.cfg) if not sp.get("size") else size
        margin = sp.get("margin", 16)
        avail = (g["BH"] - 2 * margin) * PT
        title = self.d.get("spine_title") or self.d["title"]
        author = self.book.credit("author")
        pub = self.book.credit("publisher")
        bsize = size * 0.72
        gap = 5 * PT

        def total(sz):
            w = pdfmetrics.stringWidth(title, tfont, sz) + gap + pdfmetrics.stringWidth(author, bfont, sz * 0.72)
            if pub:
                w += gap * 2 + pdfmetrics.stringWidth(pub, bfont, sz * 0.72)
            return w

        while total(size) > avail and size > 6:
            size -= 0.5
        bsize = size * 0.72
        c.saveState()
        c.translate(ox + g["SCX"] * PT, oy + (g["CH"] - g["TY"] - margin) * PT)
        c.rotate(-90)
        if op:
            c.setFillOverprint(True)
        c.setFillColor(color)
        c.setFont(tfont, size)
        c.drawString(0, -(top_em + bot_em) / 2 * size, title)
        x = pdfmetrics.stringWidth(title, tfont, size) + gap
        bt, bb_ = ts.vmetrics(bfont, self.cfg)
        c.setFont(bfont, bsize)
        c.drawString(x, -(bt + bb_) / 2 * bsize, author)
        if pub:
            c.drawString(avail - pdfmetrics.stringWidth(pub, bfont, bsize), -(bt + bb_) / 2 * bsize, pub)
        c.restoreState()

    def draw_back_extras(self, c, mode: str, ox: float, oy: float, g: dict) -> None:
        d = self.d
        base_x = ox + g["BX"] * PT
        base_y = oy + (g["CH"] - g["TY"] - g["BH"]) * PT
        safe = 12
        groove = g["GROOVE"] - g["J"]
        # ISBN 바코드: 뒤표지 오른쪽 아래(책등 쪽 홈은 피함)
        if d.get("isbn"):
            bw_mm, bh_mm = 42, 26
            x = base_x + (g["BW"] - safe - groove - bw_mm) * PT
            y = base_y + (safe + 2) * PT
            draw_isbn(c, x, y, bw_mm, bh_mm, d["isbn"], d.get("isbn_addon", ""), mode, self.cfg)
        # KC 표시 (작게, 왼쪽 아래)
        date = datetime.strptime(d.get("date"), "%Y-%m-%d")
        kc = self.kc_lines(date)
        if kc and self.d.get("cover", {}).get("kc_on_back", True):
            blk = ts.layout("\n".join(kc), font=self.font("GothicA1-Regular"), size=6.2, box="bottom-left",
                            W=g["BW"], H=g["BH"], side=None, cfg=self.cfg, mode=mode, leading=1.45,
                            w=g["BW"] * 0.5, color=self.d.get("cover", {}).get("kc_color", "dark"), min_size=5.5)
            ts.draw_block(c, blk, base_x, base_y, g["BH"])

    # ------------------------------------------------------------ 면지
    def prepare_endpapers(self) -> None:
        ep = self.d.get("endpaper", {})
        self.endpaper_imgs = []
        for i, key in enumerate(("art", "back_art")):
            if ep.get(key):
                img = Image.open(self._art_png(ep[key], True)).convert("RGB")
                self.endpaper_imgs.append(self.save_pair(img, f"endpaper{i}"))
        if not self.endpaper_imgs and ep.get("color"):
            img = Image.new("RGB", (mm2px(2 * self.W + 2 * self.B, self.book.dpi), mm2px(self.H + 2 * self.B, self.book.dpi)),
                            hex_to_rgb(ep["color"]))
            self.endpaper_imgs.append(self.save_pair(img, "endpaper0"))

    # ------------------------------------------------------------ 출력
    def build(self) -> dict:
        bk = self.book
        bk.preview_dir.mkdir(parents=True, exist_ok=True)   # 결과는 output/preview 에만 (final 자동 이동 금지)
        self.render_all()
        self.prepare_pages()
        self.prepare_cover()
        self.prepare_endpapers()
        files = {}

        # 본문
        p = bk.output_pdf("본문")
        c = self._canvas(p, (self.W + 2 * self.B) * PT, (self.H + 2 * self.B) * PT)
        for ph in self.phys:
            self.draw_page(c, ph, "print", 0, 0)
            c.showPage()
        c.save()
        self._finalize(p, trim=(self.B, self.B, self.W, self.H))
        files["interior"] = p

        # 표지
        g = self.book.cover_geom()
        p = bk.output_pdf("표지_양장")
        c = self._canvas(p, g["CW"] * PT, g["CH"] * PT)
        self.draw_cover(c, "print", 0, 0)
        c.showPage()
        c.save()
        self._finalize(p, trim=None)
        files["cover"] = p

        # 면지
        if self.endpaper_imgs:
            p = bk.output_pdf("면지")
            c = self._canvas(p, (2 * self.W + 2 * self.B) * PT, (self.H + 2 * self.B) * PT)
            for pj, _ in self.endpaper_imgs:
                c.drawImage(str(pj), 0, 0, (2 * self.W + 2 * self.B) * PT, (self.H + 2 * self.B) * PT)
                c.showPage()
            c.save()
            self._finalize(p, trim=(self.B, self.B, 2 * self.W, self.H))
            files["endpaper"] = p
        else:
            self.warnings.append("면지 그림이 없음 (endpaper.art 또는 endpaper.color 지정)")

        # 미리보기
        p = bk.output_pdf("미리보기")
        self.build_preview(p)
        files["preview"] = p
        return files

    def _canvas(self, path: Path, w: float, h: float):
        c = canvas.Canvas(str(path), pagesize=(w, h), pageCompression=1,
                          initialFontName=ts.ensure_font("GothicA1-Regular", self.cfg), initialFontSize=10)
        c.setTitle(self.d["title"])
        c.setAuthor(self.byline())
        c.setCreator("chaeheon storybook (sb.py)")
        c.setSubject(f"{self.W:g}x{self.H:g}mm 양장 그림책")
        return c

    def _finalize(self, path: Path, trim) -> None:
        """TrimBox/BleedBox, 출력 의도(FOGRA39) 넣기."""
        pdf = pikepdf.open(path, allow_overwriting_input=True)
        for page in pdf.pages:
            mb = [float(v) for v in page.MediaBox]
            page.BleedBox = pikepdf.Array(mb)
            if trim:
                x, y, w, h = trim
                page.TrimBox = pikepdf.Array([x * PT, y * PT, (x + w) * PT, (y + h) * PT])
            else:
                page.TrimBox = pikepdf.Array(mb)
        icc = Path(self.cfg["print"]["icc_cmyk"])
        if icc.exists():
            stream = pikepdf.Stream(pdf, icc.read_bytes())
            stream.N = 4
            pdf.Root.OutputIntents = pikepdf.Array([pikepdf.Dictionary(
                Type=pikepdf.Name.OutputIntent, S=pikepdf.Name.GTS_PDFX,
                OutputConditionIdentifier="FOGRA39", RegistryName="http://www.color.org",
                Info=self.cfg["print"].get("icc_name", "FOGRA39"),
                DestOutputProfile=pdf.make_indirect(stream))])
        pdf.save(path)
        pdf.close()

    # ------------------------------------------------------------ 미리보기 (펼침면, RGB)
    def build_preview(self, path: Path) -> None:
        W, H, B = self.W, self.H, self.B
        g = self.book.cover_geom()
        c = canvas.Canvas(str(path), pagesize=(g["BW"] * PT, g["BH"] * PT), pageCompression=1,
                          initialFontName=ts.ensure_font("GothicA1-Regular", self.cfg), initialFontSize=10)
        c.setTitle(f"{self.d['title']} 미리보기")
        # 앞표지
        c.setPageSize((g["BW"] * PT, g["BH"] * PT))
        self.draw_cover(c, "preview", -g["FX"] * PT, -g["TY"] * PT)
        c.showPage()
        spread = (2 * W * PT, H * PT)

        def blank(x):
            r, gg, bb = hex_to_rgb(PAPER_RGB)
            c.setFillColor(Color(r / 255, gg / 255, bb / 255))
            c.rect(x, 0, W * PT, H * PT, stroke=0, fill=1)

        def endpaper_page(idx):
            if not self.endpaper_imgs:
                return
            _, vj = self.endpaper_imgs[min(idx, len(self.endpaper_imgs) - 1)]
            c.setPageSize(spread)
            c.drawImage(str(vj), -B * PT, -B * PT, (2 * W + 2 * B) * PT, (H + 2 * B) * PT)
            c.showPage()

        def half(ph, x):
            c.saveState()
            pth = c.beginPath()
            pth.rect(x, 0, W * PT, H * PT)
            c.clipPath(pth, stroke=0, fill=0)
            self.draw_page(c, ph, "preview", x - B * PT, -B * PT)
            c.restoreState()

        endpaper_page(0)
        phys = list(self.phys)
        c.setPageSize(spread)
        blank(0)
        half(phys[0], W * PT)
        self._fold(c, W, H)
        c.showPage()
        i = 1
        while i < len(phys):
            c.setPageSize(spread)
            half(phys[i], 0)
            if i + 1 < len(phys):
                half(phys[i + 1], W * PT)
            else:
                blank(W * PT)
            self._fold(c, W, H)
            c.showPage()
            i += 2
        endpaper_page(1)
        # 뒤표지
        c.setPageSize((g["BW"] * PT, g["BH"] * PT))
        self.draw_cover(c, "preview", -g["BX"] * PT, -g["TY"] * PT)
        c.showPage()
        c.save()

    @staticmethod
    def _fold(c, W, H):
        c.saveState()
        c.setStrokeColor(Color(0, 0, 0, alpha=0.12))
        c.setLineWidth(0.6)
        c.line(W * PT, 0, W * PT, H * PT)
        c.restoreState()


# ---------------------------------------------------------------- ISBN 바코드 (EAN-13 + 부가기호 5자리)
def draw_isbn(c, x: float, y: float, w_mm: float, h_mm: float, isbn: str, addon: str, mode: str, cfg: dict) -> None:
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode.eanbc import Ean5BarcodeWidget, Ean13BarcodeWidget
    from reportlab.graphics.shapes import Drawing

    digits = re.sub(r"\D", "", isbn)
    if len(digits) != 13:
        raise SystemExit(f"ISBN 은 숫자 13자리여야 합니다: {isbn}")
    ink = CMYKColor(0, 0, 0, 1) if mode == "print" else Color(0, 0, 0)
    white = CMYKColor(0, 0, 0, 0) if mode == "print" else Color(1, 1, 1)
    font = ts.ensure_font("GothicA1-Regular", cfg)
    c.saveState()
    c.setFillColor(white)
    c.rect(x, y, w_mm * PT, h_mm * PT, stroke=0, fill=1)
    c.setFillColor(ink)
    c.setFont(font, 7.5)
    label = f"ISBN {isbn}"
    c.drawString(x + 2.5 * PT, y + (h_mm - 3.6) * PT, label)
    bc = Ean13BarcodeWidget(digits[:12])
    bc.barHeight = (h_mm - 9.5) * PT
    bc.barWidth = 0.27 * PT
    bc.fontName = font
    bc.fontSize = 7.5
    bc.barFillColor = ink
    bc.textColor = ink
    bc.fillColor = ink
    x0, y0, bw, bh = bc.getBounds()
    dr = Drawing(bw, bh)
    dr.add(bc)
    renderPDF.draw(dr, c, x + 2 * PT, y + 1.5 * PT)
    if addon:
        ad = Ean5BarcodeWidget(re.sub(r"\D", "", addon)[:5])
        ad.barHeight = (h_mm - 12) * PT
        ad.barWidth = 0.27 * PT
        ad.fontName = font
        ad.fontSize = 7
        ad.barFillColor = ink
        ad.textColor = ink
        ad.fillColor = ink
        ax0, ay0, aw, ah = ad.getBounds()
        dr2 = Drawing(aw, ah)
        dr2.add(ad)
        renderPDF.draw(dr2, c, x + 2 * PT + bw + 1.5 * PT, y + 1.5 * PT)
    c.restoreState()
