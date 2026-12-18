"""빨대 더미 심볼 생성 → art/defs-straws.svg (sb.py 가 characters.svg 와 함께 자동 주입).
   python3 gen_straws.py  (씨앗 고정이라 다시 돌려도 같은 그림)"""
import math, random, pathlib

COLORS = ["#f4a7b9", "#7cc6f0", "#c5e17a", "#f6a04d", "#b9a3e3", "#f7d65a", "#ef6f6c", "#8fe0c8"]

def heap(sym_id, vw, vh, bumps, count, smin, smax, base_fill, seed, glints=0):
    rnd = random.Random(seed)
    def h(x):
        edge = min(1.0, x / (0.1 * vw), (vw - x) / (0.1 * vw))   # 양 끝은 0으로 잦아들게
        return max(0.0, edge) ** 0.7 * sum(a * math.exp(-((x - c) / w) ** 2) for c, w, a in bumps)
    # 바닥 덩어리 (빈틈이 어둡게 보이도록)
    pts = [(x, vh - h(x)) for x in [i * vw / 80 for i in range(81)]]
    d = f"M0 {vh} " + " ".join(f"L{x:.1f} {y:.1f}" for x, y in pts) + f" L{vw} {vh} Z"
    out = [f'<symbol id="{sym_id}" viewBox="0 0 {vw} {vh}" overflow="visible">',
           f'  <path d="{d}" fill="{base_fill}"/>']
    items = []
    while len(items) < count:
        x = rnd.uniform(0, vw); y = rnd.uniform(0, vh)
        top = vh - h(x)
        if y < top + 2: continue
        s = rnd.uniform(smin, smax)
        a = rnd.uniform(-85, 85)
        items.append((y, x, s, a, rnd.choice(COLORS)))
    items.sort()
    for y, x, s, a, c in items:
        w, hh = 14 * s, 60 * s
        out.append(f'  <use href="#ch-straw" x="{x - w/2:.1f}" y="{y - hh/2:.1f}" width="{w:.1f}" height="{hh:.1f}" '
                   f'color="{c}" transform="rotate({a:.0f} {x:.1f} {y:.1f})"/>')
    # 입체감: 더미 모양 그대로 위는 밝게, 아래는 그늘 (v2)
    out.append(f'  <path d="{d}" fill="url(#g-heap-shade)"/>')
    for _ in range(glints):
        x = rnd.uniform(vw * 0.08, vw * 0.92); top = vh - h(x)
        if h(x) < 6: continue
        y = rnd.uniform(top + 2, top + h(x) * 0.6); r = rnd.uniform(1.2, 2.6)
        out.append(f'  <path d="M{x:.1f} {y - r*2:.1f} L{x + r*0.5:.1f} {y:.1f} L{x:.1f} {y + r*2:.1f} L{x - r*0.5:.1f} {y:.1f} Z '
                   f'M{x - r*2:.1f} {y:.1f} L{x:.1f} {y - r*0.5:.1f} L{x + r*2:.1f} {y:.1f} L{x:.1f} {y + r*0.5:.1f} Z" fill="#ffffff" opacity="0.9"/>')
    out.append('</symbol>')
    return "\n".join(out)

parts = [
    # 먼 섬 (수평선 위) 240×90
    heap("ch-strawpile", 240, 90, [(60, 50, 52), (128, 46, 78), (190, 40, 58), (230, 24, 20), (16, 20, 18)],
         380, 0.32, 0.48, "#b98aae", 7, glints=12),
    # 가까운 더미 (화면 아래를 채움) 320×120
    heap("ch-strawheap-near", 320, 120, [(40, 60, 70), (150, 70, 96), (260, 60, 80), (320, 30, 40)],
         260, 0.75, 1.15, "#a8739c", 11, glints=6),
    # 작은 더미 (바닷가에 밀려온 것) 120×44
    heap("ch-strawpile-small", 120, 44, [(40, 26, 30), (80, 28, 36)], 120, 0.22, 0.34, "#c48fb4", 3, glints=3),
]
svg = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 10 10">\n'
       '<!-- gen_straws.py 가 만든 빨대 더미 심볼. 손으로 고치지 말고 스크립트를 고친다. -->\n<defs>\n'
       + "\n".join(parts) + "\n</defs>\n</svg>\n")
p = pathlib.Path(__file__).parent / "art" / "defs-straws.svg"
p.write_text(svg)
print(p, len(svg) // 1024, "KB")
