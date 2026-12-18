"""검수: 한눈에 보기(contact sheet), 표지 가이드, 자동 점검, 제작사양서, 압축파일."""
from __future__ import annotations

import re
import subprocess
import zipfile
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw, ImageFont

from .art import RASTER_EXT, raster_info
from .spec import PT, Book, fonts_dir


def _font(cfg, size):
    return ImageFont.truetype(str(fonts_dir(cfg) / "GothicA1-Bold.ttf"), size)


def raster(pdf: Path, out_prefix: Path, dpi: int, first: int | None = None, last: int | None = None) -> list[Path]:
    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    for old in out_prefix.parent.glob(out_prefix.name + "-*.png"):
        old.unlink()
    cmd = ["pdftoppm", "-r", str(dpi), "-png"]
    if first:
        cmd += ["-f", str(first)]
    if last:
        cmd += ["-l", str(last)]
    subprocess.run(cmd + [str(pdf), str(out_prefix)], check=True)
    return sorted(out_prefix.parent.glob(out_prefix.name + "-*.png"))


def contact_sheet(book: Book, preview_pdf: Path, dest: Path, dpi: int = 26, cols: int = 3) -> Path:
    tmp = book.out / "cache" / "sheet"
    pngs = raster(preview_pdf, tmp / "s", dpi)
    ims = [Image.open(p).convert("RGB") for p in pngs]
    cw = max(i.width for i in ims)
    ch = max(i.height for i in ims)
    pad, lab = 14, 22
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (cw + pad) + pad, rows * (ch + pad + lab) + pad + 40), (40, 40, 44))
    d = ImageDraw.Draw(sheet)
    f = _font(book.cfg, 16)
    d.text((pad, 10), f"{book.data['title']}  ·  {book.W:g}×{book.H:g}mm  ·  본문 {book.page_count()}쪽", fill=(255, 255, 255), font=f)
    n = len(ims)
    labels = []
    pages = book.page_count()
    for k in range(n):
        if k == 0:
            labels.append("앞표지")
        elif k == n - 1:
            labels.append("뒤표지")
        elif k == 1 and book.data.get("endpaper"):
            labels.append("면지")
        elif k == n - 2 and book.data.get("endpaper"):
            labels.append("면지")
        else:
            off = 2 if book.data.get("endpaper") else 1
            s = k - off
            if s == 0:
                labels.append("· | 1")
            else:
                l = 2 * s
                labels.append(f"{l} | {l + 1}" if l + 1 <= pages else f"{l} | ·")
    for k, im in enumerate(ims):
        r, cc = divmod(k, cols)
        x = pad + cc * (cw + pad)
        y = 40 + pad + r * (ch + pad + lab)
        sheet.paste(im, (x + (cw - im.width) // 2, y + lab))
        d.text((x, y), labels[k], fill=(230, 230, 230), font=f)
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest)
    return dest


def cover_guide(book: Book, cover_pdf: Path, dest: Path, dpi: int = 40) -> Path:
    g = book.cover_geom()
    png = raster(cover_pdf, book.out / "cache" / "cg" / "c", dpi)[0]
    im = Image.open(png).convert("RGBA")
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    k = im.width / g["CW"]

    def vx(x, col, w=2):
        d.line([(x * k, 0), (x * k, im.height)], fill=col, width=w)

    def hy(y, col, w=2):
        d.line([(0, y * k), (im.width, y * k)], fill=col, width=w)

    red, blue, green, orange = (230, 30, 60, 255), (30, 110, 230, 255), (20, 170, 90, 255), (255, 150, 0, 70)
    # 판(보드) 외곽 = 접히는 선
    for x in (g["BX"], g["BX"] + g["BW"], g["FX"], g["FX"] + g["BW"]):
        vx(x, red)
    for y in (g["TY"], g["TY"] + g["BH"]):
        hy(y, red)
    # 책등
    vx(g["SX"], blue)
    vx(g["SX"] + g["SW"], blue)
    # 홈 경고 구역
    gw = g["GROOVE"]
    d.rectangle([(g["SX"] - gw) * k, 0, g["SX"] * k, im.height], fill=orange)
    d.rectangle([(g["SX"] + g["SW"]) * k, 0, (g["SX"] + g["SW"] + gw) * k, im.height], fill=orange)
    # 안전영역 12mm
    s = book.cfg["print"]["safe_mm"]
    for bx in (g["BX"], g["FX"]):
        d.rectangle([(bx + s) * k, (g["TY"] + s) * k, (bx + g["BW"] - s) * k, (g["TY"] + g["BH"] - s) * k],
                    outline=green, width=2)
    im = Image.alpha_composite(im, ov).convert("RGB")
    canvas = Image.new("RGB", (im.width, im.height + 60), (255, 255, 255))
    canvas.paste(im, (0, 0))
    dd = ImageDraw.Draw(canvas)
    f = _font(book.cfg, 15)
    dd.text((8, im.height + 8),
            f"전개도 {g['CW']:.1f}×{g['CH']:.1f}mm · 판 {g['BW']:.0f}×{g['BH']:.0f} · 책등 {g['SW']}mm · 홈 {g['J']} · 싸바리 {g['TI']}  "
            "빨강=판 접힘선 / 파랑=책등 / 주황=홈(중요 요소 금지) / 초록=안전영역", fill=(0, 0, 0), font=f)
    canvas.save(dest)
    return dest


def peek(book: Book, pdf: Path, page: int, dest: Path, dpi: int = 70) -> Path:
    png = raster(pdf, book.out / "cache" / "peek" / "p", dpi, page, page)[0]
    Image.open(png).save(dest)
    return dest


# ---------------------------------------------------------------- 점검
def check_book(book: Book) -> tuple[list[str], list[str]]:
    errors, warns = [], []
    phys = book.physical_pages()
    n = len(phys)
    if n % 4:
        errors.append(f"본문 {n}쪽 — 4의 배수가 아님 (양장 제본은 4의 배수로). {4 - n % 4}쪽을 더하거나 빼기")
    for ph in phys:
        e = book.data["pages"][ph["entry"]]
        if e.get("kind") == "spread" and ph["half"] == 0 and ph["no"] % 2:
            errors.append(f"펼침면 {e.get('art')} 이 {ph['no']}쪽(오른쪽)에서 시작 — 펼침면은 짝수쪽에서 시작해야 함")
    expect_single = f"{book.W + 2 * book.B:g}"
    expect_spread = f"{2 * book.W + 2 * book.B:g}"
    for e in book.data["pages"]:
        art = e.get("art")
        if e.get("kind") in ("story", "spread") and not art:
            errors.append(f"그림 없음: {e}")
        if art:
            p = book.art / art
            if not p.exists():
                errors.append(f"그림 파일 없음: art/{art}")
                continue
            want = expect_spread if e.get("kind") == "spread" else expect_single
            if p.suffix.lower() in RASTER_EXT:
                info = raster_info(p, float(want), book.H + 2 * book.B)
                ps = book.cfg["print"]
                if info["dpi"] < ps.get("error_image_dpi", 150):
                    errors.append(f"art/{art}: 해상도 {info['dpi']:.0f}dpi — 너무 낮음, 중단 (4K 로 다시 생성)")
                elif info["dpi"] < ps.get("min_image_dpi", 300):
                    warns.append(f"art/{art}: 실제 해상도 {info['dpi']:.0f}dpi < {ps.get('min_image_dpi', 300)}dpi (확대됨, 인쇄 시 부드러울 수 있음)")
                if info["crop"] > 0.12:
                    warns.append(f"art/{art}: 비율이 달라 {info['crop'] * 100:.0f}% 잘림 (focus 로 남길 위치 조정)")
                continue
            head = p.read_text(encoding="utf-8")[:600]
            m = re.search(r'viewBox="\s*0\s+0\s+([\d.]+)\s+([\d.]+)"', head)
            if m and f"{float(m.group(1)):g}" != want:
                errors.append(f"art/{art}: viewBox 가로 {m.group(1)} ≠ {want}mm")
        if e.get("kind") in ("story", "spread") and not (e.get("text") or e.get("texts")) and not e.get("wordless"):
            warns.append(f"글 없는 장면: art/{art} (의도했다면 \"wordless\": true)")
    cov = book.data.get("cover", {})
    if not cov.get("art"):
        warns.append("표지 그림(cover.art) 없음")
    if not book.data.get("isbn"):
        warns.append("ISBN 미입력 → 뒤표지 바코드 없음 (발급 후 book.json isbn 입력하고 build 다시)")
    if not book.cfg.get("kc", {}).get("manufacturer"):
        warns.append("KC(어린이제품 안전특별법) 표시사항 미입력 → storybook/config.json kc.manufacturer 등 채우기")
    return errors, warns


def check_pdf(path: Path, min_dpi: int = 299) -> list[str]:
    out = []
    r = subprocess.run(["pdffonts", str(path)], capture_output=True, text=True)
    for line in r.stdout.splitlines()[2:]:
        cols = line.split()
        if len(cols) >= 5 and "no" in cols[-5:-2]:
            out.append(f"{path.name}: 임베드 안 된 글꼴 {cols[0]}")
    r = subprocess.run(["pdfimages", "-list", str(path)], capture_output=True, text=True)
    for line in r.stdout.splitlines()[2:]:
        cols = line.split()
        if len(cols) > 13:
            try:
                xppi, yppi = int(cols[12]), int(cols[13])
            except ValueError:
                continue
            if min(xppi, yppi) < min_dpi:
                out.append(f"{path.name}: {cols[0]}쪽 이미지 해상도 {xppi}ppi (< {min_dpi})")
            if cols[5] not in ("cmyk",):
                out.append(f"{path.name}: {cols[0]}쪽 이미지 색공간 {cols[5]} (CMYK 아님)")
    with pikepdf.open(path) as pdf:
        for i, pg in enumerate(pdf.pages, 1):
            if "/TrimBox" not in pg.obj:
                out.append(f"{path.name}: {i}쪽 TrimBox 없음")
    return out


# ---------------------------------------------------------------- 제작사양서
def spec_sheet(book: Book, files: dict, warnings: list[str], dest: Path) -> Path:
    d, cfg = book.data, book.cfg
    g = book.cover_geom()
    S, block = book.spine()
    paper = cfg["papers"][d.get("paper") or cfg["default_paper"]]
    hc = cfg["hardcover"]
    n = book.page_count()
    scenes = sum(2 if e.get("kind") == "spread" else 1 for e in d["pages"] if e.get("kind") in ("story", "spread"))
    L = []
    L.append(f"[제작사양서] {d['title']}" + (f" — {d['subtitle']}" if d.get("subtitle") else ""))
    L.append(f"펴낸날 {d['date']}  ·  {('글·그림 ' + book.credit('author'))}")
    L.append("")
    L.append("■ 판형·본문")
    L.append(f"  판형(재단 후): 가로 {book.W:g} × 세로 {book.H:g} mm (가로형)")
    L.append(f"  본문: {n}쪽 (그림 장면 {scenes}쪽 포함) / 쪽마다 도련 사방 {book.B:g}mm → 파일 {book.W + 2 * book.B:g}×{book.H + 2 * book.B:g}mm")
    L.append(f"  용지(본문): {paper['name']} (두께 {paper['caliper_mm']}mm 가정) / 4도(CMYK) 양면")
    L.append(f"  색: CMYK, {cfg['print']['icc_name']} 변환 · 이미지 {book.dpi}dpi · 본문 검정 글자 K100 겹쳐찍기 · 글꼴 전부 임베드")
    L.append("")
    L.append("■ 제본: 양장(각양장) 싸바리")
    L.append(f"  판지 {hc['board_mm']}mm · 덮개 여유(판이 본문보다 큰 폭) {hc['square_mm']}mm · 홈 {hc['joint_mm']}mm · 싸바리 날개 {hc['turn_in_mm']}mm")
    L.append(f"  책등: {S}mm  (본문 두께 {block:.2f}mm + 판지 {hc['board_mm']}×2 + 여유 {hc['spine_extra_mm']}mm, 올림)")
    L.append(f"  표지 전개도(파일 크기): {g['CW']:.1f} × {g['CH']:.1f} mm")
    L.append(f"    = 날개 {g['TI']} + 뒤판 {g['BW']:g} + 홈 {g['J']} + 책등 {g['SW']} + 홈 {g['J']} + 앞판 {g['BW']:g} + 날개 {g['TI']}")
    L.append(f"    세로 = 날개 {g['TI']} + 판 {g['BH']:g} + 날개 {g['TI']}")
    L.append("  표지 후가공 제안: 무광 코팅 (선택: 제목 부분 UV/에폭시)")
    ep = d.get("endpaper", {})
    if files.get("endpaper"):
        L.append(f"  면지: 인쇄 면지 ({cfg['endpaper']['name']}) · 펼침 {2 * book.W:g}×{book.H:g}mm (+도련 {book.B:g}mm) · "
                 + ("앞/뒤 다른 그림 (1쪽=앞, 2쪽=뒤)" if ep.get("back_art") else "앞·뒤 같은 그림"))
    L.append("")
    L.append("■ 파일")
    for k, label in (("cover", "표지"), ("interior", "본문"), ("endpaper", "면지"), ("preview", "미리보기(화면용, 인쇄 X)")):
        if files.get(k):
            L.append(f"  {label}: {Path(files[k]).name}")
    L.append("")
    L.append("■ 인쇄소에 꼭 확인할 것")
    L.append("  1) 책등·홈·싸바리 수치 — 인쇄소 양장 전개도와 다르면 storybook/config/print_spec.json hardcover 값을 고치고 build 다시 (표지 그림은 토큰 좌표라 자동 반영)")
    L.append("  2) 본문 용지 두께 — 실제 종이 두께로 책등이 바뀜")
    L.append("  3) 면지를 인쇄 면지로 할지 색지로 할지")
    if warnings:
        L.append("")
        L.append("■ 자동 점검 메모")
        for w in warnings:
            L.append(f"  - {w}")
    dest.write_text("\n".join(L) + "\n", encoding="utf-8")
    return dest


def make_zip(book: Book, files: dict, spec: Path, dest_dir: Path) -> Path:
    d = book.data
    safe_title = re.sub(r"[\\/:*?\"<>|]", "", d["title"]).strip()
    dest_dir.mkdir(parents=True, exist_ok=True)
    z = dest_dir / f"{safe_title}_{d['date']}_출판용.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
        for k in ("cover", "interior", "endpaper"):
            if files.get(k):
                zf.write(files[k], f"{safe_title}/인쇄용/{Path(files[k]).name}")
        zf.write(spec, f"{safe_title}/제작사양서.txt")
        if files.get("preview"):
            zf.write(files["preview"], f"{safe_title}/{Path(files['preview']).name}")
    return z
