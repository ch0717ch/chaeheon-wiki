"""QA 리포트(reports/qa_report.md)와 글꼴 라이선스 기록(reports/fonts_license.txt) — RULES.md 3·4절.

자동 점검: 연령 프리셋(쪽수·펼침면당 문장/글자 수), 안전 여백, 글-배경 대비, 누락 파일, 해상도, 왜곡,
파일 크기 이상치, 글꼴 임베드·서브셋, 고채도(인쇄 색역 밖) 색, 맞춤법 일관성(따옴표·말줄임표·높임), 이름 오타, 과다 반복 단어.
대비·안전 여백 미달은 '실패'다. 결과는 output/preview 에만 있고 output/final 로 자동으로 옮기지 않는다.
"""
from __future__ import annotations

import re
import statistics
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageCms

from .art import hex_to_rgb
from .spec import SB, TOOLS, Book

HUMAN_CHECKS = [
    "표지·본문 전반에서 주인공 얼굴·복장·소품 색상이 동일한가",
    "손가락·발·사물 형태 깨짐, 의도치 않은 알파벳·외계어 노이즈가 없는가",
    "글이 올라간 자리의 배경이 너무 복잡해 가독성이 떨어지지 않는가",
    "실제 출력 사이즈로 100% 확대했을 때 깨지거나 뿌연 컷이 없는가",
    "제목·저자·판권지·ISBN·바코드 영역에 오탈자나 겹침이 없는가",
]

# 과다 반복 단어 대체 후보 (없으면 '비슷한 말로 바꾸거나 한 번 빼기')
SYNONYMS = {
    "모두": ["다 같이", "함께", "온"], "정말": ["참", "아주"], "아주": ["무척", "참"], "많은": ["수많은", "잔뜩 있는"],
    "작은": ["조그만", "꼬마"], "커다란": ["큰", "엄청 큰"], "반짝반짝": ["반들반들", "초롱초롱", "빛나는"],
    "깜짝": ["화들짝", "어머나"], "다시": ["또", "한 번 더"], "그리고": ["그러고는", "(빼기)"], "그때": ["바로 그때", "그 순간"],
    "말했어요": ["외쳤어요", "속삭였어요", "물었어요"], "보았어요": ["바라보았어요", "살펴보았어요"],
}
STOP = {"그", "이", "저", "것", "수", "등", "때", "더", "또", "안", "못", "잘", "꼭", "다"}
PARTICLES = ("에서는", "에게는", "까지", "부터", "에서", "에게", "한테", "처럼", "보다", "으로", "이랑", "랑",
             "은", "는", "이", "가", "을", "를", "의", "에", "와", "과", "도", "로", "만", "야", "아")


def _now() -> str:
    return datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- 대비
def _lum(rgb) -> float:
    def ch(v):
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def _ratio(a: float, b: float) -> float:
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _text_rgb(spec, cfg) -> tuple[int, int, int]:
    if spec in (None, "", "dark"):
        return hex_to_rgb(cfg["text"]["dark_rgb"])
    if spec == "light" or str(spec).lower() in ("#fff", "#ffffff", "white"):
        return (255, 255, 255)
    return hex_to_rgb(spec)


def block_contrast(img: Image.Image, blk, spec: dict, cfg: dict, bleed_mm: float, dpi: float) -> tuple[float, str]:
    """글 상자 아래 배경과 글자색의 대비(WCAG). 배경 픽셀의 10% 최악값 기준. halo 가 있으면 halo 와 대비."""
    tl = _lum(_text_rgb(spec.get("color"), cfg))
    if spec.get("halo") and float(spec.get("halo_w", 0.9)) >= 0.6:
        return _ratio(tl, _lum(_text_rgb(spec["halo"], cfg))), "halo"
    x0, y0, lw, lh = blk.bbox_mm()
    k = dpi / 25.4
    box = (int((bleed_mm + x0) * k), int((bleed_mm + y0) * k), int((bleed_mm + x0 + lw) * k) + 1, int((bleed_mm + y0 + lh) * k) + 1)
    crop = img.crop(box).convert("RGB")
    crop.thumbnail((160, 160))
    lums = sorted(_ratio(tl, _lum(p)) for p in crop.getdata())
    if not lums:
        return 21.0, "empty"
    return lums[max(0, int(len(lums) * 0.10) - 1)], "panel" if spec.get("panel") else "bg"


# ---------------------------------------------------------------- 글 분석
def _sentences(text: str) -> int:
    t = text.replace("\n", " ").strip()
    if not t:
        return 0
    parts = [p for p in re.split(r"(?:[.!?]+|…)[”’\"']?(?=\s|$)", t) if re.search(r"[가-힣]", p)]
    return max(1, len(parts))


def _chars(text: str) -> int:
    return len(text.replace("\n", " ").strip())


def openings(book: Book) -> list[dict]:
    """펼침 단위(짝수 왼쪽 + 홀수 오른쪽)로 이야기 글을 묶는다."""
    groups: dict[int, dict] = {}
    for ph in book.physical_pages():
        e = book.data["pages"][ph["entry"]]
        if e.get("kind") not in ("story", "spread"):
            continue
        key = ph["no"] // 2
        g = groups.setdefault(key, {"pages": [], "texts": []})
        g["pages"].append(ph["no"])
        if e.get("kind") == "spread":
            if ph["half"] == 0:
                g["texts"] += [t.get("text", "") for t in e.get("texts", [])]
        elif e.get("text"):
            g["texts"].append(e["text"])
    return [groups[k] for k in sorted(groups)]


def all_texts(book: Book) -> list[tuple[str, str]]:
    out = []
    for e in book.data["pages"]:
        tag = e.get("kind") if e.get("kind") in ("think", "author_note", "dedication", "end") else (e.get("art") or e.get("kind"))
        if e.get("kind") == "spread":
            out += [(tag, t.get("text", "")) for t in e.get("texts", [])]
        elif e.get("text") and e.get("kind") != "colophon":
            out.append((tag, e["text"]))
        if e.get("heading"):
            out.append((tag, e["heading"]))
    back = book.data.get("cover", {}).get("back", {}).get("text")
    if back:
        out.append(("뒤표지", back))
    return out


def _stem(word: str) -> str:
    for p in PARTICLES:
        if word.endswith(p) and len(word) - len(p) >= 2:
            return word[: -len(p)]
    return word


def text_checks(book: Book) -> dict:
    texts = all_texts(book)
    joined = "\n".join(t for _, t in texts)
    res = {"fail": [], "warn": [], "info": []}
    # 따옴표
    curly = len(re.findall(r"[“”]", joined))
    straight = joined.count('"')
    if curly and straight:
        res["warn"].append(f"따옴표 혼용: 둥근 “ ” {curly}개, 곧은 \" {straight}개 → 둥근 따옴표로 통일")
    sq = len(re.findall(r"[‘’]", joined)), joined.count("'")
    if sq[0] and sq[1]:
        res["warn"].append("작은따옴표 혼용 (‘ ’ 와 ')")
    # 말줄임표
    dots3 = len(re.findall(r"\.\.\.|。。。", joined))
    ell = joined.count("…")
    if dots3 and ell:
        res["warn"].append(f"말줄임표 혼용: … {ell}개, ... {dots3}개 → … 로 통일")
    # 서술 높임(해요체/해라체) — 따옴표 밖 서술문 끝
    narr = re.sub(r"[“\"‘'][^”\"’']*[”\"’']", " ", joined)
    ends = re.findall(r"([가-힣]+)[.!?…]", narr)
    yo = sum(1 for w in ends if w.endswith("요"))
    da = sum(1 for w in ends if re.search(r"(다|라|자|까)$", w))
    if yo and da:
        odd = [w for w in ends if re.search(r"(다|라|자|까)$", w)] if yo >= da else [w for w in ends if w.endswith("요")]
        res["warn"].append(f"서술 문체 혼용: 해요체 {yo}문장 / 해라체 {da}문장 → 하나로 통일 (소수 쪽: {', '.join(odd[:6])})")
    else:
        res["info"].append(f"서술 문체: {'해요체' if yo >= da else '해라체'} 통일 ({max(yo, da)}문장)")
    # 이름 오타
    names = [c.get("name") for c in book.data.get("characters", []) if c.get("name")]
    words = re.findall(r"[가-힣]+", joined)
    counts = {n: sum(1 for w in words if w.startswith(n)) for n in names}
    res["info"].append("인물 이름 등장: " + ", ".join(f"{n} {c}회" for n, c in counts.items()))
    for n in names:
        if len(n) < 2:
            continue
        # 오타 의심: 첫 글자가 같고 한 글자만 다르며, 뒤에 이름 조사가 붙은 낱말 (예: 토리→토라가). '나+는' 같은 조사 결합은 제외
        near = Counter(w[: len(n)] for w in words if len(w) >= len(n) and w[: len(n)] != n and w[0] == n[0]
                       and sum(a != b for a, b in zip(w[: len(n)], n)) == 1 and w[: len(n)] not in names
                       and w[1:len(n)] not in PARTICLES
                       and (w[len(n):] in ("가", "는", "를", "와", "야", "의", "랑", "한테", "에게", "이가", "이는", "이를")))
        for cand, c in near.items():
            res["warn"].append(f"이름 오타 의심: '{cand}' {c}회 (인물 '{n}')")
    # 금지/주의 단어 (연령 프리셋)
    preset = book.cfg.get("age_presets", {}).get(book.data.get("target_age", ""), {})
    for w in preset.get("avoid_words", []):
        if w in joined:
            res["warn"].append(f"연령({book.data.get('target_age')}) 주의 단어 '{w}' — 쉬운 말로 바꾸기")
    # 과다 반복
    keep = set(names) | {_stem(w) for w in re.findall(r"[가-힣]+", book.data.get("title", ""))} | set(book.data.get("refrain_words", []))
    story_words = [_stem(w) for tag, t in texts if tag not in ("think", "author_note", "dedication", "뒤표지")
                   for w in re.findall(r"[가-힣]+", t)]
    cnt = Counter(w for w in story_words if len(w) >= 2 and w not in STOP
                  and not any(w.startswith(k) or k.startswith(w) for k in keep))
    for w, c in cnt.most_common():
        if c < 3:
            break
        alt = SYNONYMS.get(w)
        res["warn"].append(f"반복 단어 '{w}' {c}회 → " + (" / ".join(alt) if alt else "비슷한 말로 바꾸거나 한 번 빼기")
                           + " (일부러 쓰는 후렴이면 book.json refrain_words 에 넣기)")
    return res


# ---------------------------------------------------------------- 색역(형광·고채도)
def gamut_warnings(book: Book, limit: float) -> list[str]:
    cols = set()
    for p in book.art.glob("*.svg"):
        cols |= {c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}\b", p.read_text(encoding="utf-8"))}
    if not cols:
        return []
    cols = sorted(cols)
    cfg = book.cfg["print"]
    srgb, lab = ImageCms.createProfile("sRGB"), ImageCms.createProfile("LAB")
    cmyk = ImageCms.getOpenProfile(cfg["icc_cmyk"])
    it = {"perceptual": 0, "relative": 1, "saturation": 2, "absolute": 3}[cfg["rendering_intent"]]
    src = Image.new("RGB", (len(cols), 1))
    src.putdata([hex_to_rgb(c) for c in cols])
    lab0 = ImageCms.applyTransform(src, ImageCms.buildTransform(srgb, lab, "RGB", "LAB", renderingIntent=1))
    cm = ImageCms.applyTransform(src, ImageCms.buildTransform(srgb, cmyk, "RGB", "CMYK", renderingIntent=it))
    lab1 = ImageCms.applyTransform(cm, ImageCms.buildTransform(cmyk, lab, "CMYK", "LAB", renderingIntent=1))
    bad = []
    for i, c in enumerate(cols):
        a, b = lab0.getpixel((i, 0)), lab1.getpixel((i, 0))
        # Pillow LAB: L 0-255(=0-100), a/b 는 128 이 0
        da, db = a[1] - b[1], a[2] - b[2]
        dl = (a[0] - b[0]) * 100 / 255
        de = (dl * dl + da * da + db * db) ** 0.5
        if de > limit:
            bad.append((de, c))
    bad.sort(reverse=True)
    return [f"{c} → 인쇄 시 ΔE {de:.0f} 만큼 탁해짐 (형광·고채도)" for de, c in bad[:8]] + (
        [f"…외 {len(bad) - 8}색"] if len(bad) > 8 else [])


# ---------------------------------------------------------------- PDF
def pdf_fonts(path: Path) -> list[dict]:
    r = subprocess.run(["pdffonts", str(path)], capture_output=True, text=True)
    out = []
    for line in r.stdout.splitlines()[2:]:
        cols = line.split()
        if len(cols) >= 7:
            out.append({"name": cols[0], "emb": cols[-5], "sub": cols[-4]})
    return out


def pdf_images(path: Path) -> list[dict]:
    r = subprocess.run(["pdfimages", "-list", str(path)], capture_output=True, text=True)
    out = []
    for line in r.stdout.splitlines()[2:]:
        c = line.split()
        if len(c) > 13:
            try:
                out.append({"page": int(c[0]), "w": int(c[3]), "h": int(c[4]), "color": c[5],
                            "xppi": int(c[12]), "yppi": int(c[13])})
            except ValueError:
                pass
    return out


# ---------------------------------------------------------------- 리포트
def qa_report(book: Book, builder, files: dict, extra_warn: list[str] | None = None) -> tuple[Path, bool]:
    cfg, d = book.cfg, book.data
    ps = cfg["print"]
    F, W_, I = [], [], []  # 실패, 경고, 정보
    # 1) 연령 프리셋
    age = d.get("target_age")
    preset = cfg.get("age_presets", {}).get(age)
    n = book.page_count()
    if n % int(cfg.get("page_multiple", 4)):
        F.append(f"전체 {n}쪽 — {cfg.get('page_multiple', 4)}의 배수 아님")
    if preset:
        lo, hi = preset["pages"]
        (I if lo <= n <= hi else F).append(f"전체 {n}쪽 (프리셋 {age}: {lo}~{hi}쪽)")
        slo, shi = preset["sentences_per_spread"]
        clo, chi = preset["chars_per_spread"]
        for g in openings(book):
            txt = " ".join(g["texts"])
            s, c = sum(_sentences(t) for t in g["texts"]), _chars(txt)
            where = f"{'-'.join(map(str, g['pages']))}쪽"
            if not txt.strip():
                continue
            if s > shi:
                F.append(f"{where}: {s}문장 (최대 {shi})")
            if c > chi:
                F.append(f"{where}: {c}자 (최대 {chi}자, 띄어쓰기 포함) — 「{txt[:30]}…」")
            elif c < clo:
                W_.append(f"{where}: {c}자 (권장 {clo}자 이상)")
        I.append(f"펼침면당 기준: {slo}~{shi}문장 · {clo}~{chi}자(띄어쓰기 포함) · 본문 {preset.get('body_pt', '-')}pt")
    else:
        W_.append("target_age 미지정 (book.json target_age: toddler | early_elem)")
    # 2) 조판: 넘침·안전 여백·대비
    safe, gutter = ps["safe_mm"], ps["gutter_mm"]
    c_fail, c_warn = cfg.get("contrast", {}).get("fail_below", 3.0), cfg.get("contrast", {}).get("warn_below", 4.5)
    pdpi = ps["preview_dpi"]
    contrast_rows = []
    for ph in builder.phys:
        e = d["pages"][ph["entry"]]
        kind = e.get("kind", "story")
        specs = builder.text_specs(ph)
        blocks = builder.layout_specs(specs, book.W, book.H, ph["side"], "preview", f"{ph['no']}쪽")
        img = Image.open(builder.page_imgs[ph["no"]][1]) if ph["no"] in builder.page_imgs else None
        for blk, s in blocks:
            x0, y0, lw, lh = blk.bbox_mm()
            ml = safe + (gutter if ph["side"] == "R" else 0)
            mr = book.W - safe - (gutter if ph["side"] == "L" else 0)
            short = s["text"].replace("\n", " ")[:16]
            if kind != "colophon" and (x0 < ml - 0.2 or x0 + lw > mr + 0.2 or y0 < safe - 0.2 or y0 + lh > book.H - safe + 0.2):
                F.append(f"{ph['no']}쪽 「{short}」 안전 여백 침범 (사방 {safe}mm, 제본 쪽 +{gutter}mm)")
            if kind == "colophon" and (x0 < 8 or y0 < 8 or x0 + lw > book.W - 8 or y0 + lh > book.H - 8):
                F.append(f"{ph['no']}쪽 판권 글이 재단선 8mm 안쪽을 벗어남")
            for w in blk.warnings:
                if w.startswith("글이 상자 높이") or w.startswith("한 어절"):
                    F.append(f"{ph['no']}쪽 「{short}」 {w}")
            if img is not None:
                r, how = block_contrast(img, blk, s, cfg, book.B, pdpi)
                contrast_rows.append((ph["no"], short, r, how))
                if r < c_fail:
                    F.append(f"{ph['no']}쪽 「{short}」 글-배경 대비 {r:.1f}:1 (< {c_fail}) → light/halo/panel")
                elif r < c_warn:
                    W_.append(f"{ph['no']}쪽 「{short}」 대비 {r:.1f}:1 (권장 {c_warn} 이상)")
    # 3) 파일·해상도·왜곡·크기
    for k in ("interior", "cover", "endpaper", "preview"):
        if not files.get(k) or not Path(files[k]).exists():
            (W_ if k == "endpaper" else F).append(f"파일 없음: {k}")
    min_dpi = int(ps.get("min_image_dpi", 300))
    for k in ("interior", "cover", "endpaper"):
        p = files.get(k)
        if not p:
            continue
        imgs = pdf_images(p)
        low = [i for i in imgs if min(i["xppi"], i["yppi"]) < min_dpi - 1]
        if low:
            F.append(f"{Path(p).name}: {len(low)}개 이미지 {min(min(i['xppi'], i['yppi']) for i in low)}ppi (< {min_dpi})")
        dist = [i for i in imgs if abs(i["xppi"] - i["yppi"]) > max(2, 0.01 * i["xppi"])]
        if dist:
            F.append(f"{Path(p).name}: 가로세로 비율 왜곡 이미지 {len(dist)}개 (쪽 {', '.join(str(i['page']) for i in dist[:6])})")
        if any(i["color"] != "cmyk" for i in imgs):
            F.append(f"{Path(p).name}: CMYK 아닌 이미지 있음")
        fonts = pdf_fonts(p)
        for f in fonts:
            if f["emb"] != "yes":
                F.append(f"{Path(p).name}: 글꼴 {f['name']} 임베드 안 됨")
            elif f["sub"] != "yes":
                W_.append(f"{Path(p).name}: 글꼴 {f['name']} 서브셋 아님 (전체 임베드)")
        I.append(f"{Path(p).name}: 이미지 {len(imgs)}개 · 글꼴 {len(fonts)}개 임베드(서브셋) · {Path(p).stat().st_size / 1e6:.1f}MB")
    sizes = {no: pj.stat().st_size for no, (pj, _) in builder.page_imgs.items()}
    if len(sizes) > 4:
        med = statistics.median(sizes.values())
        for no, sz in sorted(sizes.items()):
            if d["pages"][builder.phys[no - 1]["entry"]].get("art") and (sz < med * 0.2 or sz > med * 3.5):
                W_.append(f"{no}쪽 그림 파일 크기 이상치 {sz / 1e6:.1f}MB (중앙값 {med / 1e6:.1f}MB) — 빈 그림/노이즈 확인")
    # 4) 색
    for g in gamut_warnings(book, float(cfg.get("gamut_warn_delta_e", 12))):
        W_.append(f"고채도 색: {g}")
    # 5) 글
    tc = text_checks(book)
    W_ += tc["warn"]
    I += tc["info"]
    for x in extra_warn or []:
        if "ISBN" in x or "KC" in x:
            W_.append(x)
    ok = not F
    # ---- 쓰기
    L = [f"# QA 리포트 — {d['title']} ({book.version})", "",
         f"- 생성: {_now()} · 글 출처: `{book.text_source}` · 대상 연령: {age or '-'}",
         f"- 판형 {book.W:g}×{book.H:g}mm · 본문 {n}쪽 · 책등 {book.spine()[0]}mm",
         f"- 결과 파일: `output/preview/` (검수 대기) — **output/final 로 자동 이동하지 않음. 아래 사람 확인 후 직접 옮긴다.**",
         "", f"## 자동 점검: {'통과' if ok else f'실패 {len(F)}건'} · 경고 {len(W_)}건", ""]
    L += ["### 실패", *(f"- ❌ {x}" for x in F)] if F else ["### 실패", "- 없음"]
    L += ["", "### 경고", *(f"- ⚠️ {x}" for x in W_)] if W_ else ["", "### 경고", "- 없음"]
    L += ["", "### 정보", *(f"- {x}" for x in I)]
    if contrast_rows:
        L += ["", "### 글-배경 대비 (WCAG, 배경 하위 10% 기준)", "", "| 쪽 | 글 | 대비 | 기준 |", "|---|---|---|---|"]
        L += [f"| {no} | {t} | {r:.1f}:1 | {how} |" for no, t, r, how in contrast_rows]
    L += ["", "## 사람 확인 (5)", "", *(f"- [ ] {x}" for x in HUMAN_CHECKS), ""]
    dest = book.reports / "qa_report.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(L) + "\n", encoding="utf-8")
    return dest, ok


# ---------------------------------------------------------------- 글꼴 라이선스
def _font_sources() -> dict[str, str]:
    """setup.sh 의 google/fonts 경로 목록 → {파일 이름(확장자 없음): ofl 하위 경로}."""
    out = {}
    sh = (TOOLS / "setup.sh").read_text(encoding="utf-8")
    for m in re.finditer(r"^\s+([a-z0-9]+/[A-Za-z0-9_\-\[\],]+\.ttf)\s*$", sh, re.M):
        out[Path(m.group(1)).stem] = m.group(1)
    return out


def fonts_license(book: Book, files: dict) -> Path:
    used: dict[str, set[str]] = {}
    for k in ("interior", "cover", "endpaper"):
        if files.get(k):
            for f in pdf_fonts(files[k]):
                name = f["name"].split("+", 1)[-1]
                used.setdefault(name, set()).add(Path(files[k]).name)
    src = _font_sources()
    L = [f"# 글꼴 라이선스 기록 — {book.data['title']} ({book.version}) · {_now()}", "",
         "모든 글꼴은 Google Fonts(github.com/google/fonts)의 SIL Open Font License 1.1 글꼴이다.",
         "OFL 1.1: 상업 출판물 인쇄·PDF 임베드 허용, 글꼴 파일 단독 판매 금지. 원문: storybook/tools/fonts/OFL.txt", ""]
    for name in sorted(used):
        path = src.get(name, "")
        L.append(f"- {name}  | OFL 1.1 | 출처 https://github.com/google/fonts/tree/main/ofl/{path.split('/')[0] if path else '?'}"
                 f" | 임베드(서브셋): {', '.join(sorted(used[name]))}")
    dest = book.reports / "fonts_license.txt"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(L) + "\n", encoding="utf-8")
    return dest
