"""원고 보호 (RULES.md 1-3).

manuscript/draft_v0.json     최초 AI 초안 — 한 번 만들면 절대 덮어쓰지 않는다.
manuscript/story_edited.json 사람 수정본 — 도구는 쓰지 않는다. 있으면 글의 1순위.
manuscript/story_final.json  확정 원고 — 다시 쓸 때는 _backup/ 에 타임스탬프 복사 후, locked:true 항목은 그대로 둔다.

빌드 때 글은 story_edited > story_final > book.json 순서로 정해진다 (book.json 은 상자·색 같은 조판 설정).
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DRAFT, EDITED, FINAL = "draft_v0.json", "story_edited.json", "story_final.json"
EXTRA_KINDS = ("dedication", "think", "author_note")


def _now() -> str:
    return datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d-%H%M%S")


def entry_id(page: dict) -> str | None:
    if page.get("kind") in ("story", "spread", "end") and page.get("art"):
        return Path(page["art"]).stem
    if page.get("kind") in EXTRA_KINDS:
        return page["kind"]
    return None


def backup(book, path: Path) -> Path | None:
    """수정·재생성 전 _backup/ 에 타임스탬프 복사본을 남긴다."""
    if not path.exists():
        return None
    rel = path.relative_to(book.dir)
    dest = book.dir / "_backup" / rel.parent / f"{path.stem}.{_now()}{path.suffix}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, dest)
    return dest


def export_from_book(book, data: dict | None = None) -> dict:
    d = data or book.data
    entries = []
    for p in d.get("pages", []):
        eid = entry_id(p)
        if not eid:
            continue
        if p["kind"] == "spread":
            entries.append({"id": eid, "texts": [{"page": t.get("page", 0), "text": t.get("text", "")} for t in p.get("texts", [])],
                            "locked": False})
        elif p.get("text") is not None and p["kind"] != "end":
            entries.append({"id": eid, "text": p.get("text", ""), "locked": False})
    return {"title": d.get("title"), "version": d.get("version", "v1"), "target_age": d.get("target_age", ""),
            "saved_at": _now(), "entries": entries,
            "back_blurb": d.get("cover", {}).get("back", {}).get("text", "")}


def load(book, name: str) -> dict | None:
    p = book.dir / "manuscript" / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def save(book, name: str, data: dict) -> Path:
    """원고 저장. draft_v0 은 한 번만, story_edited 는 도구가 쓰지 않음, story_final 은 백업 + locked 보존."""
    p = book.dir / "manuscript" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if name == DRAFT and p.exists():
        raise SystemExit(f"{p} 는 최초 초안이라 덮어쓰지 않습니다 (규칙 1-3).")
    if name == EDITED:
        raise SystemExit("story_edited.json 은 사람이 고치는 파일이라 도구가 쓰지 않습니다 (규칙 1-3).")
    if p.exists():
        old = json.loads(p.read_text(encoding="utf-8"))
        locked = {e["id"]: e for e in old.get("entries", []) if e.get("locked")}
        data = dict(data)
        data["entries"] = [locked.get(e["id"], e) for e in data.get("entries", [])]
        backup(book, p)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def apply_manuscript(book) -> str:
    """원고 파일의 글을 book.data(메모리)에 덮어 씌운다. 반환: 글 출처 이름."""
    src = None
    for name in (EDITED, FINAL):
        m = load(book, name)
        if m:
            src = (name, m)
            break
    if not src:
        return "book.json"
    name, m = src
    by_id = {e["id"]: e for e in m.get("entries", [])}
    for p in book.data.get("pages", []):
        e = by_id.get(entry_id(p) or "")
        if not e:
            continue
        if p["kind"] == "spread" and "texts" in e:
            old = {int(t.get("page", 0)): t for t in p.get("texts", [])}
            new = []
            for t in e["texts"]:
                base = dict(old.get(int(t.get("page", 0)), {"box": "top-left"}))
                base.update({"page": t.get("page", 0), "text": t["text"]})
                new.append(base)
            p["texts"] = new
        elif "text" in e:
            p["text"] = e["text"]
    if m.get("back_blurb"):
        book.data.setdefault("cover", {}).setdefault("back", {})["text"] = m["back_blurb"]
    return f"manuscript/{name}"


def story_texts(data: dict) -> list[tuple[str, str]]:
    """(entry id, 글) 목록 — 검수용."""
    out = []
    for e in data.get("entries", []):
        if "texts" in e:
            out += [(e["id"], t["text"]) for t in e["texts"]]
        else:
            out.append((e["id"], e.get("text", "")))
    return out
