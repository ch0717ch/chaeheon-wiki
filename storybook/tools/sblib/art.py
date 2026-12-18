"""그림: SVG 준비(공용 defs·캐릭터 defs 주입, 토큰 치환) → resvg 300dpi PNG → 종이 질감 → CMYK 변환."""
from __future__ import annotations

import hashlib
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms

from .spec import ASSETS, TOOLS, Book, fonts_dir, substitute_tokens

Image.MAX_IMAGE_PIXELS = None
RESVG = TOOLS / "bin" / "resvg"
RENDER_VERSION = "2"
RASTER_EXT = {".png", ".jpg", ".jpeg", ".webp"}


# ---------------------------------------------------------------- defs
def _defs_inner(svg_text: str) -> str:
    """<defs>…</defs> 안쪽만 (여러 개면 모두 이어 붙임)."""
    svg_text = re.sub(r"<!--.*?-->", "", svg_text, flags=re.S)
    parts = re.findall(r"<defs\b[^>]*>(.*?)</defs>", svg_text, flags=re.S)
    return "\n".join(parts)


def book_defs(book: Book) -> str:
    chunks = []
    for name in ["characters.svg", *sorted(p.name for p in book.art.glob("defs*.svg"))]:
        p = book.art / name
        if p.exists():
            chunks.append(_defs_inner(p.read_text(encoding="utf-8")))
    return "\n".join(chunks)


def common_defs() -> str:
    p = ASSETS / "common-defs.svg"
    return _defs_inner(p.read_text(encoding="utf-8")) if p.exists() else ""


VOL_FILL = {"1": "url(#g-vol)", "down": "url(#g-vol-down)", "side": "url(#g-vol-side)"}
_VOL_RE = re.compile(r'<(path|ellipse|circle|rect|polygon)\b([^>]*?)\s+data-vol="([^"]*)"([^>]*?)/>', re.S)
_STRIP_RE = re.compile(r'\s+(fill|fill-opacity|stroke|stroke-width|stroke-linejoin|stroke-linecap|stroke-opacity|opacity|filter|style)="[^"]*"')


def auto_volume(svg_text: str) -> str:
    """data-vol="1|down|side" 이 붙은 도형 바로 뒤에 같은 모양 복사본을 입체 그라데이션으로 덧칠한다 (빛은 왼쪽 위)."""
    def rep(m):
        tag, a, kind, b = m.group(1), m.group(2), m.group(3), m.group(4)
        orig = f"<{tag}{a}{b}/>"
        clone_attrs = _STRIP_RE.sub("", a + b)
        return orig + f'<{tag}{clone_attrs} fill="{VOL_FILL.get(kind, VOL_FILL["1"])}" stroke="none"/>'
    return _VOL_RE.sub(rep, svg_text)


def finish_layer(book: Book, art_name: str, root: str) -> str:
    """book.json finish: 쪽 전체 마감 (가장자리 비네팅 + 색 보정). 면지·덤 쪽 등은 finish.skip 로 뺀다."""
    fin = book.data.get("finish")
    if not fin or art_name in fin.get("skip", []):
        return ""
    vb = re.search(r'viewBox="\s*([-\d.]+)\s+([-\d.]+)\s+([\d.]+)\s+([\d.]+)"', root)
    if not vb:
        return ""
    x, y, w, h = (float(v) for v in vb.groups())
    rect = f'x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}"'
    out = ['<g id="finish" pointer-events="none">']
    if fin.get("grade"):
        out.append(f'<rect {rect} fill="url(#g-grade)" opacity="{float(fin["grade"]):g}" style="mix-blend-mode:soft-light"/>')
    if fin.get("warm_light"):
        out.append(f'<rect {rect} fill="url(#g-warm-light)" opacity="{float(fin["warm_light"]):g}" style="mix-blend-mode:screen"/>')
    if fin.get("vignette"):
        out.append(f'<rect {rect} fill="url(#g-vignette)" opacity="{float(fin["vignette"]):g}" style="mix-blend-mode:multiply"/>')
    out.append("</g>")
    return "\n".join(out) + "\n"


def prepare_svg(book: Book, art_name: str, tokens: dict) -> str:
    path = book.art / art_name
    if not path.exists():
        raise SystemExit(f"그림 파일이 없습니다: {path}")
    src = path.read_text(encoding="utf-8")
    src = substitute_tokens(src, tokens, where=art_name)
    src = re.sub(r'<g\s+id="guides".*?</g>', "", src, flags=re.S)
    m = re.search(r"<svg\b[^>]*>", src)
    if not m:
        raise SystemExit(f"{art_name}: <svg> 루트가 없습니다")
    root = m.group(0)
    if "xmlns:xlink" not in root:
        root = root[:-1] + ' xmlns:xlink="http://www.w3.org/1999/xlink">'
    inject = "\n<defs>\n" + common_defs() + "\n" + book_defs(book) + "\n</defs>\n"
    body = src[m.end():]
    fin = finish_layer(book, art_name, root)
    if fin:
        k = body.rfind("</svg>")
        body = body[:k] + fin + body[k:]
    return auto_volume(src[: m.start()] + root + inject + body)


# ---------------------------------------------------------------- 렌더
def mm2px(mm: float, dpi: int) -> int:
    return int(round(mm / 25.4 * dpi))


def run_resvg(svg_text: str, out_png: Path, px_w: int, px_h: int, cfg: dict, tmp_dir: Path,
              resources_dir: Path | None = None) -> None:
    if not RESVG.exists():
        raise SystemExit("resvg 가 없습니다 → bash storybook/tools/setup.sh")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    svg_path = tmp_dir / (out_png.stem + ".svg")
    svg_path.write_text(svg_text, encoding="utf-8")
    cmd = [str(RESVG), "-w", str(px_w), "-h", str(px_h), "--use-fonts-dir", str(fonts_dir(cfg)),
           "--skip-system-fonts", "--font-family", "Gowun Dodum", "--sans-serif-family", "Gowun Dodum",
           "--serif-family", "Gowun Batang", "--cursive-family", "Gaegu", "--quiet",
           "--resources-dir", str(resources_dir or svg_path.parent), str(svg_path), str(out_png)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not out_png.exists():
        raise SystemExit(f"resvg 실패 ({out_png.name}): {r.stderr.strip()[:800]}")


def apply_texture(img: Image.Image, grain: float, mottle: float, seed: int) -> Image.Image:
    """종이 결(미세 입자) + 큰 얼룩(물감 번짐 느낌). 흰색은 거의 그대로 두고 어두운 쪽만 살짝 흔든다."""
    if grain <= 0 and mottle <= 0:
        return img
    a = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    h, w = a.shape[:2]
    rng = np.random.default_rng(seed)
    g = rng.standard_normal((h // 2 + 1, w // 2 + 1)).astype(np.float32)
    g = np.asarray(Image.fromarray(g).resize((w, h), Image.BILINEAR), dtype=np.float32)
    m = rng.standard_normal((h // 120 + 3, w // 120 + 3)).astype(np.float32)
    m = np.asarray(Image.fromarray(m).resize((w, h), Image.BICUBIC), dtype=np.float32)
    lum = a.mean(axis=2, keepdims=True)
    amount = 0.35 + 0.65 * (1.0 - lum)  # 밝은 곳은 덜
    f = 1.0 + amount * (grain * g + mottle * 0.5 * m)[..., None]
    out = np.clip(a * f, 0, 1)
    return Image.fromarray((out * 255 + 0.5).astype(np.uint8), "RGB")


def _seed(*parts: str) -> int:
    return int(hashlib.sha1("|".join(parts).encode()).hexdigest()[:8], 16)


def fit_cover(img: Image.Image, px_w: int, px_h: int, focus=(0.5, 0.5)) -> Image.Image:
    """비율이 다른 그림을 꽉 채우도록 잘라 맞춘다 (focus = 남길 중심, 0~1)."""
    iw, ih = img.size
    scale = max(px_w / iw, px_h / ih)
    nw, nh = max(px_w, round(iw * scale)), max(px_h, round(ih * scale))
    img = img.resize((nw, nh), Image.LANCZOS)
    fx, fy = focus
    x0 = int(round(min(max(fx * nw - px_w / 2, 0), nw - px_w)))
    y0 = int(round(min(max(fy * nh - px_h / 2, 0), nh - px_h)))
    return img.crop((x0, y0, x0 + px_w, y0 + px_h))


def raster_info(path: Path, w_mm: float, h_mm: float) -> dict:
    """AI 그림 등 래스터 원본의 실제 해상도(dpi)와 잘려 나갈 비율."""
    with Image.open(path) as im:
        iw, ih = im.size
    scale = max(w_mm / 25.4 * 1 / iw, h_mm / 25.4 / ih)  # inch per px
    dpi = 1 / scale
    crop_w = 1 - (w_mm / 25.4 * dpi) / iw
    crop_h = 1 - (h_mm / 25.4 * dpi) / ih
    return {"px": (iw, ih), "dpi": dpi, "crop": max(crop_w, crop_h)}


def render_art(book: Book, art_name: str, tokens: dict, w_mm: float, h_mm: float,
               dpi: int | None = None, texture: bool = True, focus=(0.5, 0.5)) -> Path:
    """art/<이름> → out/png/<이름>.png (RGB). SVG 는 resvg + 질감, PNG/JPG(AI 그림)는 크기 맞춤. 캐시 사용."""
    dpi = dpi or book.dpi
    px_w, px_h = mm2px(w_mm, dpi), mm2px(h_mm, dpi)
    src = book.art / art_name
    if not src.exists():
        raise SystemExit(f"그림 파일이 없습니다: {src}")
    raster = src.suffix.lower() in RASTER_EXT
    tex = {**book.cfg["texture"], **book.data.get("texture", {})} if texture else {"grain": 0, "mottle": 0}
    if raster:
        tex = book.data.get("raster_texture", {"grain": 0, "mottle": 0})
        body = hashlib.sha1(src.read_bytes()).hexdigest() + f"|{focus}"
    else:
        body = prepare_svg(book, art_name, tokens)
    key = hashlib.sha1(f"{RENDER_VERSION}|{body}|{px_w}x{px_h}|{tex.get('grain')}|{tex.get('mottle')}".encode()).hexdigest()[:12]
    out_dir = book.out / "png"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(art_name).stem
    final = out_dir / f"{stem}.png"
    stamp = out_dir / f"{stem}.key"
    if final.exists() and stamp.exists() and stamp.read_text() == key:
        return final
    if raster:
        img = fit_cover(Image.open(src).convert("RGB"), px_w, px_h, focus)
    else:
        raw = book.out / "cache" / f"{stem}.raw.png"
        try:
            run_resvg(body, raw, px_w, px_h, book.cfg, book.out / "cache", resources_dir=book.art)
            with Image.open(raw) as im:
                img = im.convert("RGBA")
        finally:  # 임시 파일 정리 (RULES 7) — 재개 지점은 out/png/<이름>.png + .key
            for t in (raw, raw.with_suffix(".svg")):
                t.unlink(missing_ok=True)
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img).convert("RGB")
    img = apply_texture(img, float(tex.get("grain", 0)), float(tex.get("mottle", 0)),
                        _seed(book.data.get("title", ""), stem))
    img.save(final, optimize=False, compress_level=1)
    stamp.write_text(key)
    return final


def render_many(jobs: list[tuple], workers: int | None = None) -> list[Path]:
    """jobs: [(book, art_name, tokens, w_mm, h_mm), ...]. 동시 작업 수는 config runtime.max_workers (기본 2, RULES 7)."""
    if workers is None:
        workers = int(jobs[0][0].cfg.get("runtime", {}).get("max_workers", 2)) if jobs else 1
    workers = max(1, min(workers, 2))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(render_art, *j) for j in jobs]
        return [f.result() for f in futs]


# ---------------------------------------------------------------- 색 관리
@lru_cache(maxsize=4)
def _transform(icc_path: str, intent: str):
    srgb = ImageCms.createProfile("sRGB")
    cmyk = ImageCms.getOpenProfile(icc_path)
    it = {"perceptual": 0, "relative": 1, "saturation": 2, "absolute": 3}[intent]
    return ImageCms.buildTransform(srgb, cmyk, "RGB", "CMYK", renderingIntent=it)


def to_cmyk(img: Image.Image, cfg: dict) -> Image.Image:
    p = cfg["print"]
    return ImageCms.applyTransform(img.convert("RGB"), _transform(p["icc_cmyk"], p["rendering_intent"]))


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def hex_to_cmyk(h: str, cfg: dict) -> tuple[float, float, float, float]:
    px = to_cmyk(Image.new("RGB", (1, 1), hex_to_rgb(h)), cfg).getpixel((0, 0))
    return tuple(round(v / 255, 3) for v in px)
