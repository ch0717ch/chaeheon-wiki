#!/usr/bin/env python3
"""AI 그림 생성 (레퍼런스 그림체 + 캐릭터 시트 유지). 기본: Google Gemini 이미지 모델, 선택: OpenAI gpt-image.

  python3 storybook/tools/imagegen.py check                         # API 키·접속 확인
  python3 storybook/tools/imagegen.py sheet <책> <캐릭터id>          # 캐릭터 시트 → art/ref/<id>.png
  python3 storybook/tools/imagegen.py page  <책> p01 [p02 …|all] [--force] [--prev]
  python3 storybook/tools/imagegen.py cover <책>                     # 앞/뒤표지 그림 → art/cover_front.png, cover_back.png
  python3 storybook/tools/imagegen.py endpaper <책>                  # 면지 무늬 → art/endpaper.png
  python3 storybook/tools/imagegen.py free --prompt "…" --out 경로 [--ref 그림 …] [--aspect 4:3]

키: 환경변수 GEMINI_API_KEY (또는 GOOGLE_API_KEY) / OPENAI_API_KEY.
    클라우드 세션에서는 네트워크 시크릿(generativelanguage.googleapis.com, 헤더 x-goog-api-key)으로 저장해 두면
    프록시가 넣어 주므로 환경변수가 없어도 된다 (그때는 자리표시 값으로 요청).

book.json 에서 읽는 것
  "style": "<storybook/styles/ 아래 폴더>"   → style.json 의 prompt + refs(그림체 레퍼런스 그림)
  "image": {"provider": "gemini", "model": "...", "size": "4K"}
  "characters": [{"id", "name", "look": "영어 외형 고정 묘사", "sheet": "ref/<id>.png"}]
  pages[i]: "prompt": "장면(영어 권장)", "cast": ["bori"], "art": "p01.png", "box"/"texts" (글 자리 → 비워 둘 곳)
  cover: "front_prompt", "back_prompt" / endpaper: "prompt"
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sblib.spec import SB, Book, load_config  # noqa: E402

GEMINI_ASPECTS = ["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"]
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
OPENAI_URL = "https://api.openai.com/v1/images/{op}"

RULES = ("Do NOT draw any text, letters, words, numbers, captions, speech bubbles, signatures, watermarks, borders or frames. "
         "Full-bleed illustration: the background continues to every edge.")


# ---------------------------------------------------------------- 공통
def img_cfg(book: Book | None) -> dict:
    cfg = load_config().get("image", {})
    if book:
        cfg = {**cfg, **book.data.get("image", {})}
    return cfg


def closest_aspect(w: float, h: float) -> str:
    import math
    r = w / h
    return min(GEMINI_ASPECTS, key=lambda a: abs(math.log(r) - math.log(int(a.split(":")[0]) / int(a.split(":")[1]))))


def _read_b64(p: Path) -> tuple[str, str]:
    mime = mimetypes.guess_type(str(p))[0] or "image/png"
    return mime, base64.b64encode(p.read_bytes()).decode()


def _post(url: str, data: bytes, headers: dict, timeout: int = 600) -> dict:
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:1200]
        raise RuntimeError(f"HTTP {e.code}: {body}") from None


# ---------------------------------------------------------------- Gemini
def gemini_generate(prompt: str, refs: list[Path], aspect: str, size: str | None, model: str) -> bytes:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "proxy-injected"
    parts = []
    for p in refs:
        mime, b64 = _read_b64(p)
        parts.append({"inline_data": {"mime_type": mime, "data": b64}})
    parts.append({"text": prompt})
    gen = {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect}}
    if size and "2.5-flash" not in model:
        gen["imageConfig"]["imageSize"] = size
    body = {"contents": [{"role": "user", "parts": parts}], "generationConfig": gen}
    data = _post(GEMINI_URL.format(model=model), json.dumps(body).encode(),
                 {"Content-Type": "application/json", "x-goog-api-key": key})
    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"])
    reason = data.get("promptFeedback") or [c.get("finishReason") for c in data.get("candidates", [])]
    raise RuntimeError(f"그림이 오지 않음: {reason}")


# ---------------------------------------------------------------- OpenAI
def _multipart(fields: dict, files: list[tuple[str, Path]]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    for name, p in files:
        mime = mimetypes.guess_type(str(p))[0] or "image/png"
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{p.name}\"\r\n"
                f"Content-Type: {mime}\r\n\r\n").encode() + p.read_bytes() + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), boundary


def openai_generate(prompt: str, refs: list[Path], aspect: str, model: str, quality: str = "high") -> bytes:
    key = os.environ.get("OPENAI_API_KEY") or "proxy-injected"
    w, h = (int(x) for x in aspect.split(":"))
    size = "1536x1024" if w > h else ("1024x1536" if h > w else "1024x1024")
    auth = {"Authorization": f"Bearer {key}"}
    if refs:
        data, b = _multipart({"model": model, "prompt": prompt, "size": size, "quality": quality},
                             [("image[]", p) for p in refs[:10]])
        res = _post(OPENAI_URL.format(op="edits"), data, {**auth, "Content-Type": f"multipart/form-data; boundary={b}"})
    else:
        res = _post(OPENAI_URL.format(op="generations"),
                    json.dumps({"model": model, "prompt": prompt, "size": size, "quality": quality}).encode(),
                    {**auth, "Content-Type": "application/json"})
    return base64.b64decode(res["data"][0]["b64_json"])


def generate(prompt: str, refs: list[Path], aspect: str, out: Path, cfg: dict, tries: int = 3) -> Path:
    provider = cfg.get("provider", "gemini")
    out.parent.mkdir(parents=True, exist_ok=True)
    last = None
    models = [cfg.get("model", "gemini-3-pro-image")] + list(cfg.get("fallback_models", []))
    raw = None
    while raw is None:
        model = models[0]
        for i in range(tries):
            try:
                if provider == "openai":
                    raw = openai_generate(prompt, refs, aspect, cfg.get("openai_model", "gpt-image-1"))
                else:
                    raw = gemini_generate(prompt, refs, aspect, cfg.get("size", "4K"), model)
                break
            except RuntimeError as e:
                last = e
                msg = str(e)
                if "HTTP 404" in msg or ("HTTP 400" in msg and "not found" in msg.lower()):
                    break  # 모델 이름이 없음 → 다음 후보
                if any(code in msg for code in ("HTTP 400", "HTTP 401", "HTTP 403")):
                    raise SystemExit(f"[imagegen] {msg}")
                time.sleep(5 * (i + 1))
        if raw is None:
            models.pop(0)
            if provider == "openai" or not models:
                raise SystemExit(f"[imagegen] 실패: {last}")
            print(f"[imagegen] 모델 {model} 사용 불가 → {models[0]} 로 재시도")
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    # 후보 보관(덮어쓰기 전 이전 그림은 _old 로)
    if out.exists():
        hist = out.parent / "_old"
        hist.mkdir(exist_ok=True)
        out.rename(hist / f"{out.stem}_{int(time.time())}{out.suffix}")
    if out.suffix.lower() in (".jpg", ".jpeg"):
        im.save(out, quality=95, subsampling=0)
    else:
        im.save(out)
    log = out.parent / "_prompts.jsonl"
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"out": out.name, "aspect": aspect, "refs": [str(r) for r in refs], "prompt": prompt,
                            "px": im.size, "provider": provider, "model": model}, ensure_ascii=False) + "\n")
    print(f"[imagegen] {out}  {im.size[0]}×{im.size[1]}px  ({aspect}, refs {len(refs)})")
    return out


# ---------------------------------------------------------------- 프롬프트 조립
def style_of(book: Book) -> tuple[str, list[Path]]:
    sid = book.data.get("style")
    if not sid:
        return "", []
    d = SB / "styles" / sid
    sj = d / "style.json"
    if not sj.exists():
        raise SystemExit(f"스타일 설정이 없습니다: {sj}")
    s = json.loads(sj.read_text(encoding="utf-8"))
    refs = [d / r for r in s.get("refs", [])]
    return s.get("prompt", ""), [r for r in refs if r.exists()]


def char_map(book: Book) -> dict:
    return {c["id"]: c for c in book.data.get("characters", [])}


def text_area(entry: dict, half: int | None = None) -> str:
    specs = entry.get("texts") or ([entry] if entry.get("text") is not None else [])
    if half is not None:
        specs = [s for s in specs if int(s.get("page", 0)) == half]
    names = []
    for s in specs:
        b = s.get("box", "top")
        if isinstance(b, list):
            names.append("the area reserved for text")
        else:
            names.append(b.replace("-", " ") + " area")
    return ", ".join(dict.fromkeys(names))


def load_bible(book: Book) -> dict:
    """bible/style_bible.json · bible/characters.json (RULES 2). 사용자 승인 전이면 경고만 한다."""
    out = {}
    for key, name in (("style", "style_bible.json"), ("characters", "characters.json")):
        p = book.dir / "bible" / name
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if data.get("approval", {}).get("status") != "approved":
                print(f"[bible] {name} 아직 사용자 승인 전 (approval.status) — 시범컷만 만들고 멈출 것", file=sys.stderr)
            out[key] = data.get("characters", []) if key == "characters" else data
    return out


def compose(book: Book, scene: str, cast: list[str], *, kind: str, text_hint: str = "", extra_rules: str = "") -> tuple[str, list[Path]]:
    style_prompt, style_refs = style_of(book)
    chars = char_map(book)
    refs = list(style_refs)
    lines = [f"Children's picture book illustration, {kind}. Audience: ages 3-7. Warm, gentle, readable shapes."]
    if style_prompt or style_refs:
        lines.append("ART STYLE: " + (style_prompt or "") +
                     (" Match the medium, brushwork, line quality, texture, colour palette and character proportions "
                      "of the attached STYLE REFERENCE images exactly." if style_refs else ""))
    bible = load_bible(book)
    sb = bible.get("style", {})
    if sb:
        lines.append("STYLE BIBLE (fixed for the whole book): medium = " + sb.get("medium_en", sb.get("medium", ""))
                     + "; lighting = " + sb.get("lighting_en", sb.get("lighting", ""))
                     + ("; palette = " + ", ".join(sb["palette"]) if sb.get("palette") else ""))
        if sb.get("forbidden_en") or sb.get("forbidden"):
            lines.append("NEVER include: " + "; ".join(sb.get("forbidden_en") or sb.get("forbidden")))
    elif book.data.get("palette"):
        lines.append("PALETTE: " + ", ".join(book.data["palette"]))
    traits = {c["id"]: c for c in bible.get("characters", [])}
    cast_lines = []
    for cid in cast:
        c = chars.get(cid)
        if not c:
            raise SystemExit(f"characters 에 없는 id: {cid}")
        sheet = book.art / c["sheet"] if c.get("sheet") else None
        if sheet and sheet.exists():
            refs.append(sheet)
        imm = traits.get(cid, {}).get("immutable_traits_en") or traits.get(cid, {}).get("immutable_traits")
        cast_lines.append(f"- {c.get('name', cid)} ({cid}): {c.get('look') or c.get('desc', '')}"
                          + (f" IMMUTABLE: {'; '.join(imm)}." if imm else "")
                          + (" — must look exactly like its CHARACTER SHEET reference." if sheet and sheet.exists() else ""))
    if cast_lines:
        lines.append("CHARACTERS (identical design, colours, outfit and proportions in every picture):\n" + "\n".join(cast_lines))
    lines.append("SCENE: " + scene)
    comp = ["Keep faces and important details at least 8% away from every edge (the page will be trimmed)."]
    if sb.get("text_safe_area_en"):
        comp.append(sb["text_safe_area_en"])
    if text_hint:
        comp.append(f"Leave a calm, simple, uncluttered space in the {text_hint} for the story text — no characters or busy details there.")
    if extra_rules:
        comp.append(extra_rules)
    lines.append("COMPOSITION: " + " ".join(comp))
    lines.append(RULES)
    if len(refs) > 1:
        lines.append(f"Reference images attached in order: {len(style_refs)} style reference(s), then character sheet(s).")
    return "\n".join(lines), refs[:14]


# ---------------------------------------------------------------- 명령
def cmd_check(a) -> None:
    cfg = img_cfg(None)
    print(f"provider={cfg.get('provider')} model={cfg.get('model')} size={cfg.get('size')}")
    print("GEMINI_API_KEY", "있음" if (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")) else "없음(네트워크 시크릿 사용 시 정상)")
    try:
        out = Path(a.out) if a.out else SB / "tools" / "assets" / "out" / "imagegen_check.png"
        generate("A tiny watercolor illustration of a single red apple on white paper. " + RULES, [], "1:1", out,
                 {**cfg, "size": "1K"}, tries=1)
        print("[check] 접속·키 정상")
    except SystemExit as e:
        print("[check] 실패:", e)
        raise


def cmd_sheet(a) -> None:
    bk = Book(a.book)
    c = char_map(bk).get(a.char)
    if not c:
        raise SystemExit(f"characters 에 {a.char} 가 없습니다")
    cfg = img_cfg(bk)
    style_prompt, style_refs = style_of(bk)
    prompt = (
        "Character model sheet for a children's picture book. "
        + (f"ART STYLE: {style_prompt} Match the attached STYLE REFERENCE images exactly. " if (style_prompt or style_refs) else "")
        + f"CHARACTER: {c.get('name', a.char)} — {c.get('look') or c.get('desc', '')}. "
        "Show the same character 4 times on a plain warm off-white background, evenly spaced in one row: "
        "front view, three-quarter view, side view, and back view, full body, neutral friendly expression; "
        "below them a small row of 4 face expressions (happy, surprised, sad, sleepy). "
        "Identical colours, outfit, proportions in every view. Clean, flat background, no shadows except a soft ground shadow. "
        + RULES.replace("Full-bleed illustration: the background continues to every edge.", "")
    )
    out = bk.art / (c.get("sheet") or f"ref/{a.char}.png")
    generate(prompt, style_refs, "16:9", out, cfg)
    if not c.get("sheet"):
        c["sheet"] = str(out.relative_to(bk.art))
        bk.save()


def _page_jobs(bk: Book, targets: list[str]) -> list[dict]:
    pages = bk.data["pages"]
    if targets == ["all"]:
        return [p for p in pages if p.get("prompt")]
    sel = []
    for t in targets:
        name = t if "." in t else None
        for p in pages:
            art = p.get("art") or ""
            if (name and art == name) or (not name and Path(art).stem == t):
                sel.append(p)
    if not sel:
        raise SystemExit(f"해당 쪽을 찾지 못함: {targets}")
    return sel


def cmd_page(a) -> None:
    bk = Book(a.book)
    cfg = img_cfg(bk)
    W, H, B = bk.W, bk.H, bk.B
    pages = bk.data["pages"]
    for e in _page_jobs(bk, a.targets):
        if not e.get("prompt"):
            print(f"[skip] {e.get('art')}: prompt 없음")
            continue
        art = e.get("art") or ""
        if not art.lower().endswith((".png", ".jpg", ".jpeg")):
            raise SystemExit(f"{art}: AI 그림 쪽은 art 를 .png/.jpg 로 지정")
        out = bk.art / art
        if out.exists() and not a.force:
            print(f"[skip] {art} 있음 (--force 로 다시)")
            continue
        spread = e.get("kind") == "spread"
        aspect = closest_aspect((2 * W if spread else W) + 2 * B, H + 2 * B)
        if spread:
            hint = "; ".join(x for x in (text_area(e, 0) and f"left half: {text_area(e, 0)}",
                                          text_area(e, 1) and f"right half: {text_area(e, 1)}") if x)
            kind = "a wide double-page spread (left and right pages of an open book)"
            extra = "Nothing important on the vertical centre line (book gutter): keep faces and key objects 10% away from the centre."
        else:
            hint = text_area(e)
            kind = "a single full page"
            extra = ""
        prompt, refs = compose(bk, e["prompt"], e.get("cast", []), kind=kind, text_hint=hint, extra_rules=extra)
        if a.prev:
            idx = pages.index(e)
            for prevp in reversed(pages[:idx]):
                pa = prevp.get("art") or ""
                if pa.lower().endswith((".png", ".jpg", ".jpeg")) and (bk.art / pa).exists():
                    refs = (refs + [bk.art / pa])[:14]
                    prompt += "\nThe last attached image is the PREVIOUS PAGE: keep continuity of lighting, place and outfits."
                    break
        if a.dry:
            print(f"--- {art} ({aspect}) refs={[str(r) for r in refs]}\n{prompt}\n")
            continue
        generate(prompt, refs, aspect, out, cfg)


def cmd_cover(a) -> None:
    bk = Book(a.book)
    cfg = img_cfg(bk)
    g = bk.cover_geom()
    cov = bk.data.get("cover", {})
    # 앞판 + 홈 + 날개(도련) 만큼, 뒤판도 같은 크기
    w = g["BW"] + g["J"] + g["TI"]
    h = g["CH"]
    aspect = closest_aspect(w, h)
    for side, key, hint in (("front", "front_prompt", "upper third (the book title goes there)"),
                            ("back", "back_prompt", "upper half (the back-cover blurb goes there)")):
        if not cov.get(key):
            continue
        out = bk.art / f"cover_{side}.png"
        if out.exists() and not a.force:
            print(f"[skip] {out.name} 있음")
            continue
        prompt, refs = compose(bk, cov[key], cov.get(f"{side}_cast", []), kind=f"the {side} cover of a hardcover picture book",
                               text_hint=hint, extra_rules="Extend the background generously: about 6% of every edge will wrap around the board.")
        generate(prompt, refs, aspect, out, cfg)


def cmd_endpaper(a) -> None:
    bk = Book(a.book)
    cfg = img_cfg(bk)
    ep = bk.data.get("endpaper", {})
    if not ep.get("prompt"):
        raise SystemExit("endpaper.prompt 가 없습니다")
    aspect = closest_aspect(2 * bk.W + 2 * bk.B, bk.H + 2 * bk.B)
    prompt, refs = compose(bk, ep["prompt"] + " A seamless, evenly distributed decorative repeat pattern of small motifs from the story on a soft plain background.",
                           [], kind="the endpaper pattern of a hardcover picture book")
    generate(prompt, refs, aspect, bk.art / ep.get("art", "endpaper.png"), cfg)


def cmd_free(a) -> None:
    cfg = img_cfg(Book(a.book) if a.book else None)
    generate(a.prompt + "\n" + RULES, [Path(r) for r in a.ref or []], a.aspect, Path(a.out), cfg)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("check"); p.add_argument("--out"); p.set_defaults(fn=cmd_check)
    p = sp.add_parser("sheet"); p.add_argument("book"); p.add_argument("char"); p.set_defaults(fn=cmd_sheet)
    p = sp.add_parser("page"); p.add_argument("book"); p.add_argument("targets", nargs="+")
    p.add_argument("--force", action="store_true"); p.add_argument("--prev", action="store_true")
    p.add_argument("--dry", action="store_true", help="프롬프트만 출력"); p.set_defaults(fn=cmd_page)
    p = sp.add_parser("cover"); p.add_argument("book"); p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_cover)
    p = sp.add_parser("endpaper"); p.add_argument("book"); p.set_defaults(fn=cmd_endpaper)
    p = sp.add_parser("free"); p.add_argument("--prompt", required=True); p.add_argument("--out", required=True)
    p.add_argument("--ref", nargs="*"); p.add_argument("--aspect", default="4:3"); p.add_argument("--book")
    p.set_defaults(fn=cmd_free)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
