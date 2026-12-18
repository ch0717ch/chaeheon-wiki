"""아카이빙 (RULES.md 5절): archive/revision_log.md, archive/generation_manifest.json, archive/publish_meta.json/.md.

- revision_log: draft_v0(최초 초안) ↔ story_final(확정) 차이, 사람 수정(story_edited) 횟수와 사유.
- generation_manifest: 만든 도구·그림 방식·프롬프트 버전·시각·파일 지문. Claude 모델의 정확한 ID 는 적지 않는다.
- publish_meta: 제목·대상 연령·소개(3줄/400자)·작가 소개·키워드·KDC 후보(참고용)·차례 요약·AI 활용 고지 초안.
  publish_meta.json 은 사람이 다듬는 파일이라, 없을 때만 틀을 만들고 .md 는 매번 json 에서 다시 쓴다.
"""
from __future__ import annotations

import difflib
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import manuscript as ms
from .spec import Book


def _now() -> str:
    return datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")


def _flat(m: dict | None) -> dict[str, str]:
    if not m:
        return {}
    out = {}
    for e in m.get("entries", []):
        if "texts" in e:
            out[e["id"]] = "\n".join(t["text"] for t in e["texts"])
        else:
            out[e["id"]] = e.get("text", "")
    if m.get("back_blurb"):
        out["뒤표지"] = m["back_blurb"]
    return out


def revision_log(book: Book) -> Path:
    draft = ms.load(book, ms.DRAFT)
    final = ms.load(book, ms.FINAL)
    edited = ms.load(book, ms.EDITED)
    a, b = _flat(draft), _flat(edited or final)
    ids = list(dict.fromkeys(list(a) + list(b)))
    changed = [i for i in ids if a.get(i, "") != b.get(i, "")]
    ca = sum(len(v.replace("\n", "")) for v in a.values())
    cb = sum(len(v.replace("\n", "")) for v in b.values())
    L = [f"# 개정 기록 — {book.data['title']} ({book.version})", "",
         f"- 작성: {_now()}",
         f"- 비교: `manuscript/{ms.DRAFT}` (최초 AI 초안) → `manuscript/{ms.EDITED if edited else ms.FINAL}`",
         f"- 바뀐 항목 {len(changed)} / 전체 {len(ids)} · 글자 수 {ca} → {cb} ({cb - ca:+d})"]
    if edited:
        n_ed = sum(1 for i in ids if _flat(final).get(i, "") != _flat(edited).get(i, ""))
        L.append(f"- 사람 수정(story_edited) 항목 {n_ed}개")
    else:
        L.append("- 사람 수정(story_edited) 0개 — 아직 사용자가 직접 고친 원고 없음")
    notes = (edited or final or {}).get("notes", [])
    if notes:
        L += ["", "## 수정 사유"] + [f"- {x}" for x in notes]
    L += ["", "## 항목별 차이", ""]
    for i in changed:
        L.append(f"### {i}")
        L.append("```diff")
        L += [ln for ln in difflib.unified_diff(a.get(i, "").splitlines(), b.get(i, "").splitlines(), lineterm="", n=0)
              if not ln.startswith(("---", "+++", "@@"))]
        L.append("```")
    dest = book.archive / "revision_log.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(L) + "\n", encoding="utf-8")
    return dest


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def generation_manifest(book: Book) -> Path:
    d = book.data
    mode = d.get("art_mode", "svg")
    img = d.get("image", {})
    files = []
    for sub in (book.preview_dir, book.art, book.bible, book.manuscript):
        if sub.exists():
            for p in sorted(sub.iterdir()):
                if p.is_file() and not p.name.startswith("."):
                    files.append({"path": str(p.relative_to(book.dir)), "bytes": p.stat().st_size, "sha256": _sha(p)})
    man = {
        "title": d["title"], "version": book.version, "generated_at": _now(),
        "text": {"tool": "Claude Code (Anthropic Claude)", "source": book.text_source,
                 "prompt_version": d.get("prompt_version", f"story-{book.version}")},
        "art": {"mode": mode,
                "tool": "Claude Code (Anthropic Claude) — SVG 코드 직접 작성 + resvg 렌더" if mode == "svg"
                else f"{img.get('provider', 'gemini')} 이미지 생성",
                "image_model": img.get("model") if mode == "ai" else None,
                "prompt_version": d.get("art_prompt_version", f"art-{book.version}"),
                "style": d.get("style"), "bible": [str(p.relative_to(book.dir)) for p in sorted(book.bible.glob("*.json"))]},
        "pipeline": {"builder": "storybook/tools/sb.py", "icc": book.cfg["print"].get("icc_name"), "dpi": book.dpi},
        "files": files,
    }
    dest = book.archive / "generation_manifest.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(man, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dest


def publish_meta(book: Book) -> tuple[Path, Path]:
    d = book.data
    pj = book.archive / "publish_meta.json"
    pj.parent.mkdir(parents=True, exist_ok=True)
    if not pj.exists():
        tmpl = {
            "title": d["title"], "subtitle": d.get("subtitle", ""), "target_age": d.get("target_age", ""),
            "reading_age": d.get("age", ""), "intro_3lines": ["", "", ""], "intro_400": "",
            "author_bio": book.credit("author_bio") or "(작가 소개 — 사용자 작성)",
            "keywords": [], "kdc_candidates": [{"code": "813.8", "label": "한국 아동문학(동화)", "note": "참고용 — 최종 분류는 국립중앙도서관 CIP"}],
            "contents_summary": d.get("logline", ""),
            "ai_notice": "이 책의 글 초안과 그림은 AI 도구를 활용해 만들었으며, 최종 원고와 구성은 사람이 검토·확정했습니다.",
        }
        pj.write_text(json.dumps(tmpl, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    m = json.loads(pj.read_text(encoding="utf-8"))
    L = [f"# 출판 메타데이터 — {m['title']}" + (f" : {m['subtitle']}" if m.get("subtitle") else ""), "",
         f"- 대상 연령: {m.get('reading_age') or ''} ({m.get('target_age', '')})",
         f"- 판형: {book.W:g}×{book.H:g}mm 양장 · {book.page_count()}쪽", "",
         "## 소개 (3줄)", *(f"> {x}" for x in m.get("intro_3lines", [])), "",
         f"## 소개 (400자 · 현재 {len(m.get('intro_400', ''))}자)", m.get("intro_400", ""), "",
         "## 작가 소개", m.get("author_bio", ""), "",
         "## 키워드", ", ".join(m.get("keywords", [])), "",
         "## KDC 후보 (참고용)", *(f"- {k['code']} {k['label']} — {k.get('note', '')}" for k in m.get("kdc_candidates", [])), "",
         "## 내용 요약", m.get("contents_summary", ""), "",
         "## AI 활용 고지 (초안)", m.get("ai_notice", ""), ""]
    pm = book.archive / "publish_meta.md"
    pm.write_text("\n".join(L), encoding="utf-8")
    return pj, pm
