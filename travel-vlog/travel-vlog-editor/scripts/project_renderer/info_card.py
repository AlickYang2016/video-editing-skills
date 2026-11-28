# Guide card (transport / tickets / tips) as one rounded, semi-transparent panel: white title, light-grey detail lines,
# left aligned, a thin accent bar on the left, slides in a little from the right. Replaces the old per-line yellow boxes.
import os
from PIL import ImageFont
from renderer_config import font_path
_f = {}
def _w(text, size, bold):
    k = (size, bold)
    if k not in _f: _f[k] = ImageFont.truetype(font_path("msyhbd.ttc", "NotoSansCJKsc-Bold.otf", "NotoSansCJK-Bold.ttc", "SourceHanSansSC-Bold.otf") if bold else font_path("msyh.ttc", "NotoSansCJKsc-Regular.otf", "NotoSansCJK-Regular.ttc", "SourceHanSansSC-Regular.otf"), size)
    b = _f[k].getbbox(text); return b[2] - b[0]

def rrect(w, h, r):
    return (f"m {r} 0 l {w - r} 0 b {w} 0 {w} 0 {w} {r} l {w} {h - r} b {w} {h} {w} {h} {w - r} {h} "
            f"l {r} {h} b 0 {h} 0 {h} 0 {h - r} l 0 {r} b 0 0 0 0 {r} 0")

def card(lines, a, b, ts, W, top=60, right=60, vert=False, ts_layer=3, light=False):
    """ASS Dialogue lines for one card shown from a to b (seconds)."""
    T, L = 54, 40                        # title / detail font sizes
    padx, pady, gap, lgap = 42, 30, 18, 12
    title, rest = lines[0], lines[1:]
    cw = max([_w(title, T, True)] + [_w(x, L, False) for x in rest]) + padx * 2 + 8
    ch = pady * 2 + T + (gap + len(rest) * (L + lgap) - lgap if rest else 0) + 6
    x1 = (W - cw) // 2 if vert else W - right - cw
    y1 = top
    ta, tb = ts(a), ts(b)
    bg, bar, tc, lc = (("&HF6F6F6&", "&H30&"), "&H3C39E4&", "&H202020&", "&H505050&") if light else (("&H4A4036&", "&H80&"), "&HFFFFFF&", "&HFFFFFF&", "&HEEEEEE&")
    mv = lambda x, y: f"\\move({x + 40},{y},{x},{y},0,350)\\fad(300,300)"
    out = [f"Dialogue: {ts_layer},{ta},{tb},Card,,0,0,0,,{{\\an7{mv(x1, y1)}\\1c{bg[0]}\\1a{bg[1]}\\bord0\\shad0\\p1}}{rrect(cw, ch, 22)}{{\\p0}}",
           f"Dialogue: {ts_layer},{ta},{tb},Card,,0,0,0,,{{\\an7{mv(x1 + 16, y1 + pady + 4)}\\1c{bar}\\1a&H10&\\bord0\\shad0\\p1}}m 0 0 l 5 0 l 5 {T - 6} l 0 {T - 6}{{\\p0}}",
           f"Dialogue: {ts_layer + 1},{ta},{tb},Card,,0,0,0,,{{\\an7{mv(x1 + padx + 8, y1 + pady - 4)}\\fs{T}\\b1\\shad0\\1c{tc}}}{title}"]
    y = y1 + pady + T + gap
    for x in rest:
        out.append(f"Dialogue: {ts_layer + 1},{ta},{tb},Card,,0,0,0,,{{\\an7{mv(x1 + padx + 8, y)}\\fs{L}\\b0\\shad0\\1c{lc}}}{x}")
        y += L + lgap
    return out

STYLE = "Style: Card,Microsoft YaHei,36,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,1,0,1,0,1,7,0,0,0,1"

def rect(lines, W, top=60, right=60, vert=False):
    """Screen rectangle a card occupies (including the 40 px slide-in), for the layout board."""
    T, L = 54, 40; padx, pady, gap, lgap = 42, 30, 18, 12
    title, rest = lines[0], lines[1:]
    cw = max([_w(title, T, True)] + [_w(x, L, False) for x in rest]) + padx * 2 + 8
    ch = pady * 2 + T + (gap + len(rest) * (L + lgap) - lgap if rest else 0) + 6
    x1 = (W - cw) // 2 if vert else W - right - cw
    return (x1, top, min(W, x1 + cw + 40), top + ch)
