# One screen-layout board for every overlay of an episode (travel-vlog-editor skill: overlays never stack).
# Each element reserves a rectangle for a time window; later elements look for a free window (or slot) instead of
# drawing on top. The finished board is written next to the ASS so check_layout.py can verify it pairwise.
import json, os
from PIL import ImageFont
from renderer_config import font_path
_f = {}
def font(size, bold=True, face=None):
    k = (size, bold, face)
    if k not in _f:
        if face == "serif":
            _f[k] = ImageFont.truetype(font_path("NotoSerifSC-VF.ttf", "NotoSerifCJKsc-Black.otf", "NotoSerifSC-Black.otf"), size)
            try: _f[k].set_variation_by_name(b"Black")
            except OSError: pass   # a static Black face has no variation axis
        else:
            _f[k] = ImageFont.truetype(font_path("msyhbd.ttc", "NotoSansCJKsc-Bold.otf", "NotoSansCJK-Bold.ttc", "SourceHanSansSC-Bold.otf") if bold else font_path("msyh.ttc", "NotoSansCJKsc-Regular.otf", "NotoSansCJK-Regular.ttc", "SourceHanSansSC-Regular.otf"), size)
    return _f[k]
def tw(text, size, bold=True, face=None):
    return font(size, bold, face).getlength(text) if text else 0

def hit(r, q, pad=10):
    return r[0] < q[2] + pad and q[0] < r[2] + pad and r[1] < q[3] + pad and q[1] < r[3] + pad

class Board:
    def __init__(self, W, H):
        self.W, self.H, self.items, self.zones = W, H, [], []   # zones: (t0, t1, why) where no overlay may appear
    def busy(self, t0, t1, rect, kinds=None):
        return [x for x in self.items if x["t0"] < t1 and t0 < x["t1"] and hit(rect, x["rect"]) and (kinds is None or x["kind"] in kinds)]
    def in_zone(self, t0, t1):
        return [z for z in self.zones if z[0] < t1 and t0 < z[1]]
    def add(self, kind, t0, t1, rect, label=""):
        self.items.append({"kind": kind, "t0": round(t0, 2), "t1": round(t1, 2), "rect": [int(v) for v in rect], "label": label[:30]})
    def find(self, t0, dur, rect, lo, hi, avoid_zones=True, step=0.25, min_dur=None):
        """Earliest start >= t0 (then latest start < t0, down to lo) where [start, start+dur] is free and ends by hi.
        The duration may shrink to min_dur to fit. Returns (start, dur) or None."""
        min_dur = min_dur or dur
        cands = [t0 + k * step for k in range(int(max(0, hi - t0) / step) + 1)] + [t0 - k * step for k in range(1, int(max(0, t0 - lo) / step) + 1)]
        for d in [dur] + ([min_dur] if min_dur < dur else []):
            for s in cands:
                e = s + d
                if s < lo or e > hi + 1e-6: continue
                if self.busy(s, e, rect): continue
                if avoid_zones and self.in_zone(s, e): continue
                return s, d
        return None
    def dump(self, path):
        json.dump({"items": self.items, "zones": self.zones}, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=0)

# ---- rectangles of the series' elements (1920x1080 landscape) ----
def sub_rect(txt, en, ja, ml, W, H, mv=50):
    """Three-language subtitle block at the bottom, centred between MarginL ml and the right margin."""
    left, right = (ml or 60), W - 60; width = right - left
    rows = 0; widest = 0
    for t, sz, lh in ((txt, 66, 80), (en, 44, 56), (ja, 40, 50)):
        if not t: continue
        w = tw(t, sz, sz == 66 or True); n = max(1, int(w // width) + 1); rows += n * lh; widest = max(widest, min(w, width))
    cx = (left + right) / 2
    return (cx - widest / 2 - 8, H - mv - rows - 6, cx + widest / 2 + 8, H - mv + 8)

def chapter_rect(title, en, ja, sub, W, H, up=40):
    cx, cy = W / 2, H / 2
    w = max(tw(title, 100), tw(en, 44), tw(ja, 40)) + 100   # it slides in from 80 px left
    h = 100 * 1.2 + (56 if en else 0) + (50 if ja else 0)
    r = [cx - w / 2 - 80, cy - up - h / 2, cx + w / 2, cy - up + h / 2]
    if sub: r[3] = max(r[3], cy - up + 190 + 30); r[0] = min(r[0], cx - tw(sub, 46, False) / 2)
    return tuple(r)

def route_rect(x0, span, ry):
    return (x0 - 70, ry - 16, x0 + span + 70, ry + 14 + 38 + 26)   # top strip: labels 38 + romaji 22

def image_rect(img, H, W, h_frac=0.36, left=False):
    from PIL import Image
    iw, ih = Image.open(img).size; oh = int(H * h_frac) + 10; ow = int(iw * (oh - 10) / ih) + 10
    return (60, 150, 60 + ow, 150 + oh) if left else (W - 60 - ow, 150, W - 60, 150 + oh)

MAP_RECT = (28, 28, 28 + 604, 28 + 414)
