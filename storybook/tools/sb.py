#!/usr/bin/env python3
"""동화책 제작 도구.

  python3 storybook/tools/sb.py init  --title "제목" --scenes 16 [--spreads 5,11] [--mode ai|svg] [--style 폴더] [--fonts round] [--size random|270x210]
  python3 storybook/tools/sb.py plan   <책폴더>        # 쪽 배치표 (몇 쪽이 왼쪽/오른쪽인지, 펼침면 위치)
  python3 storybook/tools/sb.py chars  <책폴더>        # 캐릭터 모델 시트 (art/characters.svg 의 symbol 전부) → out/chars.png
  python3 storybook/tools/sb.py assets                 # 공용 심볼 카탈로그 → storybook/tools/assets/out/catalog.png
  python3 storybook/tools/sb.py render <책폴더> [이름…] # 그림만 PNG 로 (빠른 확인용, out/png/)
  python3 storybook/tools/sb.py manuscript <책폴더> [--draft] [--final [파일]]  # 원고 보호: draft_v0(한 번만) / story_final(백업)
  python3 storybook/tools/sb.py build  <책폴더> [--zip]  # 단계 4·5: output/preview/ 에 PDF + reports/qa_report.md + fonts_license.txt
  python3 storybook/tools/sb.py check  <책폴더>        # 쪽수·펼침면·글꼴 임베드·해상도·CMYK·TrimBox 점검
  python3 storybook/tools/sb.py peek   <책폴더> <쪽번호|cover|endpaper> [--dpi 70]
  python3 storybook/tools/sb.py archive <책폴더>       # 단계 6: archive/ revision_log · generation_manifest · publish_meta

규칙은 storybook/RULES.md. 결과는 output/preview 에만 쓰고 output/final 로는 사용자 승인 후 사람이 옮긴다.
<책폴더> 는 storybook/books/ 아래 폴더 이름이나 경로.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sblib import qa  # noqa: E402
from sblib.art import mm2px, render_art, run_resvg  # noqa: E402
from sblib.spec import ASSETS, BOOKS, Book, load_config, recent_sizes, slugify, today  # noqa: E402

# ---------------------------------------------------------------- 템플릿
SVG_HEAD = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            'width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">\n')


def page_template(label: str, W, H, B, spread: bool, side_note: str) -> str:
    PW = 2 * W + 2 * B if spread else W + 2 * B
    PH = H + 2 * B
    fold = f" 접히는 선 x={B + W:g} (좌우 10mm 안에 얼굴·글 금지)." if spread else ""
    return (SVG_HEAD.format(w=f"{PW:g}", h=f"{PH:g}") +
            f"<!-- {label} | 캔버스 {PW:g}×{PH:g}mm (도련 {B:g}mm 포함), 단위 mm. 재단선 x {B:g}~{PW - B:g}, y {B:g}~{PH - B:g}.\n"
            f"     안전영역: 재단선 안 12mm (+제본 쪽 8mm{side_note}).{fold}\n"
            "     배경은 캔버스 끝까지(도련 포함) 채운다. 공용 심볼 #c-*, 필터 #f-*, 캐릭터 #ch-* 는 자동 주입. -->\n"
            f'  <rect width="{PW:g}" height="{PH:g}" fill="#f3ead9"/>\n'
            "</svg>\n")


COVER_TEMPLATE = (
    SVG_HEAD.format(w="{{CW}}", h="{{CH}}") +
    "<!-- 양장 싸바리 표지 전개도 (단위 mm). 숫자 대신 {{토큰}} 을 쓰면 책등 두께가 바뀌어도 자동으로 맞는다.\n"
    "     왼쪽부터: 날개 TI | 뒤판 BW (x=BX) | 홈 J | 책등 SW (x=SX) | 홈 J | 앞판 BW (x=FX) | 날개 TI.  세로: 날개 TY | 판 BH | 날개.\n"
    "     토큰: CW CH BW BH BX SX SW FX TY TI J FCX(앞판 가운데) BCX SCX CY. 식도 됨: {{FX+20}}, {{BH/2}}.\n"
    "     배경은 전개도 끝까지(날개 포함) 채운다. 앞판 그림은 translate({{FX}} {{TY}}) 안에서 0..BW × 0..BH 좌표로.\n"
    "     제목·지은이·책등 글자·뒤표지 소개글은 book.json cover 설정으로 글꼴째 얹힌다(그림에 쓰지 않아도 됨). -->\n"
    '  <rect width="{{CW}}" height="{{CH}}" fill="#f2e3c6"/>\n'
    '  <g transform="translate({{BX}} {{TY}})">\n    <!-- 뒤표지 -->\n  </g>\n'
    '  <g transform="translate({{FX}} {{TY}})">\n    <!-- 앞표지 -->\n  </g>\n'
    "</svg>\n")

COVER_AI_TEMPLATE = (
    SVG_HEAD.format(w="{{CW}}", h="{{CH}}") +
    "<!-- 양장 싸바리 표지 (AI 그림 모드). imagegen.py cover 가 만든 cover_back.png / cover_front.png 를 앉히고 책등은 색 띠.\n"
    "     그림은 판 + 홈 + 날개까지 덮는다 (preserveAspectRatio slice = 넘치는 부분은 잘림). 책등 색은 표지 그림에서 고른다.\n"
    "     토큰: CW CH BW BH BX SX SW FX TY TI J. 제목·지은이·책등 글자·소개글은 book.json cover 설정으로 얹힌다. -->\n"
    '  <rect width="{{CW}}" height="{{CH}}" fill="#e9dcc3"/>\n'
    '  <image href="cover_back.png" x="0" y="0" width="{{BX+BW+J}}" height="{{CH}}" preserveAspectRatio="xMidYMid slice"/>\n'
    '  <image href="cover_front.png" x="{{FX-J}}" y="0" width="{{CW-FX+J}}" height="{{CH}}" preserveAspectRatio="xMidYMid slice"/>\n'
    '  <rect x="{{SX}}" y="0" width="{{SW}}" height="{{CH}}" fill="#3d5a80"/>\n'
    "</svg>\n")

ENDPAPER_TEMPLATE = (
    SVG_HEAD.format(w="{{PW}}", h="{{PH}}") +
    "<!-- 면지 (펼침 2W + 도련). 접히는 선 x={{FOLD}}. 이야기 속 소품을 반복 무늬로 (pattern 또는 use 반복). -->\n"
    '  <rect width="{{PW}}" height="{{PH}}" fill="#efe2c8"/>\n'
    "</svg>\n")

CHAR_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 100 100">\n'
    "<!-- 이 책의 캐릭터·소품 정의. 여기 <defs> 안의 모든 것이 모든 쪽에 자동 주입된다.\n"
    "     규칙: 부품은 <g id=\"ch-이름-부품\">, 포즈는 <symbol id=\"ch-이름-포즈\" viewBox=\"0 0 100 140\"> (발끝 = 아래 가운데).\n"
    "     포즈 심볼은 부품을 <use href=\"#ch-이름-head\"/> 로 재사용 → 모든 장면에서 같은 얼굴·같은 색.\n"
    "     장면에서는 <use href=\"#ch-이름-포즈\" x=\"..\" y=\"..\" width=\"..\" height=\"..\"/>.\n"
    "     확인: python3 storybook/tools/sb.py chars <책폴더> → out/chars.png -->\n"
    "<defs>\n</defs>\n</svg>\n")


# ---------------------------------------------------------------- init
def plan_pages(scenes: int, spreads: set[int], mode: str = "svg") -> list[dict]:
    """title → (dedication) → 장면들 → end → (think, author_note) → colophon. 4의 배수 + 펼침면 짝수 시작."""
    ext = ".png" if mode == "ai" else ".svg"
    ai = {"prompt": "", "cast": []} if mode == "ai" else {}
    story = []
    for i in range(1, scenes + 1):
        if i in spreads:
            story.append({"kind": "spread", "art": f"s{i:02d}{ext}", **ai, "texts": [{"page": 0, "text": "", "box": "top-left"}]})
        else:
            story.append({"kind": "story", "art": f"p{i:02d}{ext}", **ai, "text": "", "box": "top"})
    story_pages = sum(2 if p["kind"] == "spread" else 1 for p in story)

    def build(dedication: bool, after: list[str]):
        pages = [{"kind": "title", "art": f"title{ext}", **ai}]
        if dedication:
            pages.append({"kind": "dedication", "text": "", "font": "accent", "size": 15, "box": "center"})
        pages += story
        pages.append({"kind": "end", "art": f"end{ext}", **ai})
        for k in after:
            if k == "think":
                pages.append({"kind": "think", "heading": "생각해 보아요", "text": "", "box": "left", "w": 150})
            elif k == "author_note":
                pages.append({"kind": "author_note", "heading": "작가의 말", "text": "", "box": "left", "w": 150})
        pages.append({"kind": "colophon"})
        return pages

    for ded in (False, True):
        for after in ([], ["think"], ["think", "author_note"]):
            pages = build(ded, after)
            n = sum(2 if p["kind"] == "spread" else 1 for p in pages)
            no, ok = 0, True
            for p in pages:
                if p["kind"] == "spread" and (no + 1) % 2:
                    ok = False
                no += 2 if p["kind"] == "spread" else 1
            if n % 4 == 0 and ok:
                return pages
    raise SystemExit(f"장면 {scenes}개(펼침면 {sorted(spreads)})로는 4의 배수·펼침면 짝수 시작을 맞출 수 없음 → 펼침면 위치를 한 장면 옮기기")


def cmd_init(a) -> None:
    cfg = load_config()
    date = a.date or today()
    if a.size and a.size != "random":
        w, h = (int(x) for x in a.size.lower().split("x"))
    else:
        recent = set(recent_sizes(cfg["avoid_recent_sizes"]))
        pool = [tuple(s) for s in cfg["trim_sizes"] if tuple(s) not in recent] or [tuple(s) for s in cfg["trim_sizes"]]
        w, h = random.SystemRandom().choice(pool)
    if w <= h:
        raise SystemExit("가로형 판형이어야 합니다 (가로 > 세로)")
    sets = {s["id"]: s for s in cfg["font_sets"]}
    fs = sets[a.fonts] if a.fonts else random.SystemRandom().choice(cfg["font_sets"])
    slug = a.slug or slugify(a.title)
    d = BOOKS / f"{date}-{slug}"
    if (d / "book.json").exists() and not a.force:
        raise SystemExit(f"이미 있음: {d} (--force 로 덮어쓰기)")
    (d / "art").mkdir(parents=True, exist_ok=True)
    spreads = {int(x) for x in a.spreads.split(",")} if a.spreads else set()
    pages = plan_pages(a.scenes, spreads, a.mode)
    book = {
        "title": a.title, "subtitle": a.subtitle or "", "date": date, "age": a.age,
        "art_mode": a.mode, "style": a.style or "",
        "logline": "", "theme": "",
        "trim": {"w": w, "h": h}, "paper": a.paper or cfg["default_paper"],
        "font_set": fs["id"], "fonts": {"title": fs["title"], "body": fs["body"], "accent": fs["accent"]},
        "text": {"size": cfg["text"]["size_pt"], "color": "dark"},
        "isbn": "", "isbn_addon": "",
        "characters": [], "palette": [],
        "cover": {
            "art": "cover.svg",
            "title": {"box": "top", "size": 46, "color": "#ffffff", "halo": "#4a3426", "halo_w": 1.1},
            "byline": {"box": "bottom", "size": 14, "color": "#ffffff", "halo": "#4a3426", "halo_w": 0.6},
            "spine": {"color": "dark"},
            "back": {"text": "", "box": "top", "color": "dark"},
        },
        "endpaper": {"art": "endpaper.svg"},
        "pages": pages,
    }
    if a.mode == "ai":
        book["cover"].update({"front_prompt": "", "front_cast": [], "back_prompt": "", "back_cast": []})
        book["endpaper"] = {"art": "endpaper.png", "prompt": ""}
    (d / "book.json").write_text(json.dumps(book, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    B = cfg["print"]["bleed_mm"]
    bk = Book(d)
    for ph in bk.physical_pages():
        e = pages[ph["entry"]]
        art = e.get("art")
        if not art or (d / "art" / art).exists() or ph["half"] == 1 or not art.endswith(".svg"):
            continue
        spread = e["kind"] == "spread"
        note = "" if spread else (", 오른쪽 쪽 → 제본은 왼쪽" if ph["side"] == "R" else ", 왼쪽 쪽 → 제본은 오른쪽")
        label = f"{ph['no']}쪽{'~' + str(ph['no'] + 1) + '쪽 펼침면' if spread else ''} ({e['kind']})"
        (d / "art" / art).write_text(page_template(label, w, h, B, spread, note), encoding="utf-8")
    tmpl = [("cover.svg", COVER_AI_TEMPLATE if a.mode == "ai" else COVER_TEMPLATE)]
    if a.mode != "ai":
        tmpl += [("endpaper.svg", ENDPAPER_TEMPLATE), ("characters.svg", CHAR_TEMPLATE)]
    for name, body in tmpl:
        if not (d / "art" / name).exists():
            (d / "art" / name).write_text(body, encoding="utf-8")
    print(f"[init] {d.relative_to(BOOKS.parent.parent)}")
    print(f"  판형 {w}×{h}mm (가로형, 랜덤) · 글꼴 {fs['id']} ({fs['mood']}) · 본문 {bk.page_count()}쪽 · 책등 {bk.spine()[0]}mm")
    print_plan(bk)


# ---------------------------------------------------------------- plan
def print_plan(bk: Book) -> None:
    print("  쪽  면  종류        그림          글")
    for ph in bk.physical_pages():
        e = bk.data["pages"][ph["entry"]]
        txt = e.get("text") or " / ".join(t.get("text", "") for t in e.get("texts", []) if int(t.get("page", 0)) == (ph["half"] or 0))
        txt = (txt or "").replace("\n", " ")[:34]
        side = "오른" if ph["side"] == "R" else "왼"
        kind = e.get("kind", "story") + (f"[{ph['half']}]" if ph["half"] is not None else "")
        print(f"  {ph['no']:>2}  {side:<2}  {kind:<11} {str(e.get('art') or '-'):<13} {txt}")
    errs, _ = qa.check_book(bk)
    for e in errs:
        print("  [오류]", e)


def cmd_plan(a) -> None:
    bk = Book(a.book)
    print(f"{bk.data['title']} · {bk.W:g}×{bk.H:g}mm · {bk.page_count()}쪽 · 책등 {bk.spine()[0]}mm")
    print_plan(bk)


# ---------------------------------------------------------------- render / chars / assets
def cmd_render(a) -> None:
    from sblib.pdfbuild import Builder
    bk = Book(a.book)
    t = time.time()
    if a.names:
        for n in a.names:
            n = n if n.endswith(".svg") else n + ".svg"
            spread = any(e.get("art") == n and e.get("kind") == "spread" for e in bk.data["pages"])
            if n == bk.data.get("cover", {}).get("art"):
                g = bk.cover_geom()
                p = render_art(bk, n, g, g["CW"], g["CH"])
            elif n in (bk.data.get("endpaper", {}).get("art"), bk.data.get("endpaper", {}).get("back_art")):
                p = render_art(bk, n, bk.endpaper_tokens(), 2 * bk.W + 2 * bk.B, bk.H + 2 * bk.B)
            else:
                p = render_art(bk, n, bk.page_tokens(spread), (2 * bk.W if spread else bk.W) + 2 * bk.B, bk.H + 2 * bk.B)
            print(" ", p.relative_to(bk.dir))
    else:
        Builder(bk).render_all()
    print(f"[render] {time.time() - t:.1f}s → {bk.out / 'png'}")


def _symbol_sheet(defs_text: str, all_defs_book: Book | None, dest: Path, cell: float = 55, cols: int = 6,
                  prefix: str = "") -> Path:
    syms = re.findall(r'<symbol\b[^>]*\bid="([^"]+)"', defs_text)
    syms = [s for s in syms if s.startswith(prefix)]
    if not syms:
        raise SystemExit("symbol 이 없습니다")
    rows = (len(syms) + cols - 1) // cols
    W, H = cols * cell, rows * (cell + 8) + 4
    body = [f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
    for i, s in enumerate(syms):
        r, c = divmod(i, cols)
        x, y = c * cell, r * (cell + 8)
        body.append(f'<rect x="{x + 2}" y="{y + 2}" width="{cell - 4}" height="{cell - 4}" rx="3" fill="#f3efe6"/>')
        body.append(f'<use href="#{s}" x="{x + 5}" y="{y + 4}" width="{cell - 10}" height="{cell - 10}" color="#7aa860"/>')
        body.append(f'<text x="{x + cell / 2}" y="{y + cell + 4}" font-size="4" text-anchor="middle" '
                    f'font-family="Gothic A1" fill="#333">{s}</text>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{W}mm" '
           f'height="{H}mm" viewBox="0 0 {W} {H}"><defs>{defs_text}</defs>' + "".join(body) + "</svg>")
    cfg = load_config()
    run_resvg(svg, dest, mm2px(W, 60), mm2px(H, 60), cfg, dest.parent / "tmp")
    return dest


def cmd_chars(a) -> None:
    from sblib.art import book_defs, common_defs
    bk = Book(a.book)
    bk.out.mkdir(exist_ok=True)
    defs = book_defs(bk)
    dest = _symbol_sheet(common_defs() + "\n" + defs, bk, bk.out / "chars.png", prefix=a.prefix or "")
    print(f"[chars] {dest}")


def cmd_assets(a) -> None:
    from sblib.art import common_defs
    out = ASSETS / "out"
    out.mkdir(exist_ok=True)
    dest = _symbol_sheet(common_defs(), None, out / "catalog.png", prefix="c-")
    print(f"[assets] {dest}")


# ---------------------------------------------------------------- build / check / peek
def cmd_build(a) -> None:
    """단계 4: PDF 빌드 → output/preview 에만 (output/final 자동 이동 금지). 단계 5 QA 리포트까지 만든다."""
    import shutil
    from sblib import report
    from sblib.pdfbuild import Builder
    bk = Book(a.book)
    errs, warns = qa.check_book(bk)
    if errs:
        for e in errs:
            print("[오류]", e)
        raise SystemExit(1)
    t = time.time()
    b = Builder(bk)
    files = b.build()
    min_dpi = int(bk.cfg["print"].get("min_image_dpi", 300)) - 1
    pdf_issues = []
    for k in ("interior", "cover", "endpaper"):
        if files.get(k):
            pdf_issues += qa.check_pdf(files[k], min_dpi)
    contact = qa.contact_sheet(bk, files["preview"], bk.out / "contact.png")
    guide = qa.cover_guide(bk, files["cover"], bk.out / "cover_guide.png")
    allw = b.warnings + warns + pdf_issues
    spec = qa.spec_sheet(bk, files, allw, bk.output_pdf("제작사양서").with_suffix(".txt"))
    shutil.copy2(guide, bk.output_pdf("표지전개도_검수").with_suffix(".png"))
    rep, ok = report.qa_report(bk, b, files, allw)
    lic = report.fonts_license(bk, files)
    shutil.rmtree(bk.out / "cache" / "sheet", ignore_errors=True)   # 임시 파일 정리
    shutil.rmtree(bk.out / "cache" / "cg", ignore_errors=True)
    print(f"[build] {time.time() - t:.1f}s · 본문 {bk.page_count()}쪽 · 판형 {bk.W:g}×{bk.H:g} · 책등 {bk.spine()[0]}mm · 글 {bk.text_source}")
    for k, p in files.items():
        print(f"  {k:9s} {p}  ({p.stat().st_size / 1e6:.1f}MB)")
    print(f"  contact   {contact}\n  guide     {guide}\n  spec      {spec}\n  qa        {rep}  ({'통과' if ok else '실패 있음'})\n  fonts     {lic}")
    if a.zip:
        z = qa.make_zip(bk, files, spec, Path(a.zip_dir) if a.zip_dir else bk.out)
        print(f"  zip       {z} ({z.stat().st_size / 1e6:.1f}MB)")
    if allw:
        print("[점검 메모]")
        for w in allw:
            print("  -", w)
    print("[다음] reports/qa_report.md 의 실패를 고치고, 사람 확인 5개는 사용자 몫. output/final 로는 승인 후 직접 옮긴다.")


def _print_pdf(bk: Book, label: str) -> Path:
    p = bk.output_pdf(label)
    if not p.exists():
        raise SystemExit(f"{p} 이 없습니다 → 먼저 build")
    return p


def cmd_check(a) -> None:
    bk = Book(a.book)
    errs, warns = qa.check_book(bk)
    min_dpi = int(bk.cfg["print"].get("min_image_dpi", 300)) - 1
    for label in ("본문", "표지_양장", "면지"):
        if bk.output_pdf(label).exists():
            errs += qa.check_pdf(bk.output_pdf(label), min_dpi)
    for e in errs:
        print("[오류]", e)
    for w in warns:
        print("[메모]", w)
    print("[check]", "통과" if not errs else f"오류 {len(errs)}개")
    if errs:
        raise SystemExit(1)


def cmd_peek(a) -> None:
    bk = Book(a.book)
    if a.page == "cover":
        pdf, page = _print_pdf(bk, "표지_양장"), 1
    elif a.page == "endpaper":
        pdf, page = _print_pdf(bk, "면지"), 1
    else:
        pdf, page = _print_pdf(bk, "본문"), int(a.page)
    dest = bk.out / f"peek_{a.page}.png"
    qa.peek(bk, pdf, page, dest, a.dpi)
    print(f"[peek] {dest}")


# ---------------------------------------------------------------- 원고 / 아카이브
def cmd_manuscript(a) -> None:
    """--draft: book.json 글로 manuscript/draft_v0.json (한 번만). --final [파일]: story_final.json 저장(백업·locked 보존)."""
    from sblib import manuscript as ms
    bk = Book(a.book)
    if a.draft:
        raw = json.loads((bk.dir / "book.json").read_text(encoding="utf-8"))  # 원고 적용 전 원래 글
        print("[manuscript]", ms.save(bk, ms.DRAFT, ms.export_from_book(bk, raw)))
    if a.final is not None:
        data = json.loads(Path(a.final).read_text(encoding="utf-8")) if a.final else ms.export_from_book(bk)
        data.setdefault("version", bk.version)
        print("[manuscript]", ms.save(bk, ms.FINAL, data))
    if not a.draft and a.final is None:
        for name in (ms.DRAFT, ms.EDITED, ms.FINAL):
            m = ms.load(bk, name)
            print(f"  {name:20s} {'있음 · ' + str(len(m.get('entries', []))) + '항목' if m else '-'}")
        print(f"  빌드 글 출처: {bk.text_source}")


def cmd_archive(a) -> None:
    """단계 6: archive/revision_log.md · generation_manifest.json · publish_meta.json/.md"""
    from sblib import archive
    bk = Book(a.book)
    for p in (archive.revision_log(bk), archive.generation_manifest(bk), *archive.publish_meta(bk)):
        print("[archive]", p)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("init")
    p.add_argument("--title", required=True)
    p.add_argument("--subtitle")
    p.add_argument("--scenes", type=int, default=16, help="그림 장면 수 (펼침면은 1장면=2쪽)")
    p.add_argument("--spreads", help="펼침면으로 할 장면 번호, 예: 5,11")
    p.add_argument("--size", help="random(기본) 또는 270x210")
    p.add_argument("--fonts", help="config.json font_sets id (기본: 랜덤)")
    p.add_argument("--paper")
    p.add_argument("--mode", choices=["ai", "svg"], default="svg", help="ai = imagegen.py 로 그림 생성, svg = 직접 그리기")
    p.add_argument("--style", help="storybook/styles/ 아래 그림체 폴더 이름")
    p.add_argument("--age", default="4~7세")
    p.add_argument("--date")
    p.add_argument("--slug")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_init)
    for name, fn in (("plan", cmd_plan), ("check", cmd_check)):
        p = sp.add_parser(name)
        p.add_argument("book")
        p.set_defaults(fn=fn)
    p = sp.add_parser("render")
    p.add_argument("book")
    p.add_argument("names", nargs="*")
    p.set_defaults(fn=cmd_render)
    p = sp.add_parser("chars")
    p.add_argument("book")
    p.add_argument("--prefix", default="ch-")
    p.set_defaults(fn=cmd_chars)
    p = sp.add_parser("assets")
    p.set_defaults(fn=cmd_assets)
    p = sp.add_parser("build")
    p.add_argument("book")
    p.add_argument("--zip", action="store_true", help="압축파일도 만들기 (기본: 안 만듦, PDF 개별 전달)")
    p.add_argument("--zip-dir")
    p.set_defaults(fn=cmd_build)
    p = sp.add_parser("manuscript")
    p.add_argument("book")
    p.add_argument("--draft", action="store_true", help="draft_v0.json 만들기 (이미 있으면 거부)")
    p.add_argument("--final", nargs="?", const="", default=None, help="story_final.json 저장 (파일 경로를 주면 그 내용)")
    p.set_defaults(fn=cmd_manuscript)
    p = sp.add_parser("archive")
    p.add_argument("book")
    p.set_defaults(fn=cmd_archive)
    p = sp.add_parser("peek")
    p.add_argument("book")
    p.add_argument("page")
    p.add_argument("--dpi", type=int, default=70)
    p.set_defaults(fn=cmd_peek)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
