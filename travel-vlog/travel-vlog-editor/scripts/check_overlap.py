# Overlay collision check for a finished subs.ass (route bar / place caption / cards / chapter title once kept colliding; TRN-03).
# Estimates every Dialogue's on-screen box from \pos/\move, \an, font size and text width, groups them by element kind and
# reports any two kinds that are on screen at the same time with boxes that intersect. Talk/VO subtitles count as one kind.
# usage: check_overlap.py <subs.ass> [video.mp4 frames_dir] [--json]  -> prints collisions; with a video, saves one frame per collision.
# A collision is broken (qa.md: overlays may share the screen, never the same spot): exit 1 when there is any, else 0.
import re, sys, os, subprocess
from PIL import ImageFont

KIND = {"Talk": "subtitle", "VO": "subtitle", "Quote": "subtitle", "Caption": "subtitle", "Chapter": "chapter", "ChapterSub": "chapter",
        "Big": "chapter", "Route": "route", "PlaceJP": "place", "Place": "place", "Label": "place", "Card": "card", "Info": "card",
        "Archive": "card", "Ending": "ending", "Sign": "ending"}
UNKNOWN = {}   # styles the table does not know: still checked (each style, or style:event-name, is its own kind) and listed
# fonts: the renderer's own files when given (CHECK_FONTS="Courier New=/path/x.ttf;=/path/cjk.ttc"), else common system
# locations, else a width estimate - the check never stops just because a Windows font is missing
_FONT_FILES = {"Courier New": ["courbd.ttf", "Courier New Bold.ttf", "DejaVuSansMono-Bold.ttf"], "Consolas": ["consola.ttf", "DejaVuSansMono.ttf"],
               "": ["msyh.ttc", "NotoSansCJK-Regular.ttc", "NotoSansSC-Regular.otf", "PingFang.ttc", "wqy-microhei.ttc"]}
_DIRS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"), "/usr/share/fonts", "/usr/local/share/fonts", "/System/Library/Fonts",
         "/Library/Fonts", os.path.expanduser("~/.fonts")]
_USER = dict(kv.split("=", 1) for kv in os.environ.get("CHECK_FONTS", "").split(";") if "=" in kv)
_F, _PATH = {}, {}
def _find(fn):
    if fn in _USER: return _USER[fn]
    for name in _FONT_FILES.get(fn, _FONT_FILES[""]):
        for d in _DIRS:
            if not os.path.isdir(d): continue
            if os.path.exists(os.path.join(d, name)): return os.path.join(d, name)
            for root, _, files in os.walk(d):
                if name in files: return os.path.join(root, name)
    return None
def tw(t, fs, fn=""):
    key = fn if fn in _FONT_FILES or fn in _USER else ""
    if key not in _PATH: _PATH[key] = _find(key)
    path = _PATH[key]
    if path:
        if (path, fs) not in _F: _F[(path, fs)] = ImageFont.truetype(path, max(1, int(fs)))
        return _F[(path, fs)].getlength(t)
    return sum(fs if ord(c) > 0x2E80 else fs * 0.58 for c in t)   # no font file: CJK full width, Latin about 0.58 em

def sec(t):
    h, m, s = t.split(":"); return int(h) * 3600 + int(m) * 60 + float(s)

def boxes(path):
    W, H = 1920, 1080; styles = {}; out = []
    for l in open(path, encoding="utf-8-sig"):
        if l.startswith("PlayResX:"): W = int(l.split(":")[1])
        if l.startswith("PlayResY:"): H = int(l.split(":")[1])
        if l.startswith("Style:"):
            f = [x.strip() for x in l[6:].split(",")]
            styles[f[0]] = {"fs": float(f[2]), "an": int(f[18]), "ml": int(f[19]), "mr": int(f[20]), "mv": int(f[21])}
        if not l.startswith("Dialogue:"): continue
        p = l.rstrip("\n").split(",", 9); st = p[3]; kind = KIND.get(st)
        if not kind:   # e.g. landscape.py writes every overlay as "Base": tell them apart by the event Name when there is one
            kind = f"{st}:{p[4]}" if p[4].strip() else st
            UNKNOWN[st] = UNKNOWN.get(st, 0) + 1
        txt = p[9]; t0, t1 = sec(p[1]), sec(p[2]); S = styles.get(st, {"fs": 40, "an": 2, "ml": 0, "mr": 0, "mv": 0})
        tags = "".join(re.findall(r"\{([^}]*)\}", txt))
        if re.search(r"\\blur[3-9]\d", tags) and "\\p1" in tags: continue   # soft vignette behind the caption: not a visible element
        if re.search(r"\\1a&HF[0-9A-F]&|\\alpha&HF[0-9A-F]&", tags) and "\\t(" not in tags: continue
        an = int((re.findall(r"\\an(\d)", tags) or [S["an"]])[-1])
        mv = re.findall(r"\\move\(([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+)", tags); ps = re.findall(r"\\pos\(([-\d.]+),([-\d.]+)\)", tags)
        x = y = None; dx = dy = 0.0
        if mv:   # a moving overlay is checked along its whole path: its box spans the start and end positions
            x, y = float(mv[0][2]), float(mv[0][3]); dx, dy = float(mv[0][0]) - x, float(mv[0][1]) - y
        elif ps: x, y = float(ps[0][0]), float(ps[0][1])
        def add(x0, y0, x1, y1):
            out.append((kind, t0, t1, min(x0, x0 + dx), min(y0, y0 + dy), max(x1, x1 + dx), max(y1, y1 + dy), st))
        if "\\p1" in tags:   # vector drawing: bbox of its points, offset by pos (an7 drawings at pos(0,0) carry absolute coords)
            pts = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", re.sub(r"\{[^}]*\}", "", txt))]
            if len(pts) < 4: continue
            xs, ys = pts[0::2], pts[1::2]; bw, bh = max(xs) - min(xs), max(ys) - min(ys)
            if x is None: x, y = 0, 0
            if an == 7 or (x == 0 and y == 0): x0, y0 = x + min(xs), y + min(ys)
            else:
                x0 = x - bw / 2 if an in (2, 5, 8) else (x - bw if an in (3, 6, 9) else x)
                y0 = y - bh / 2 if an in (4, 5, 6) else (y - bh if an in (1, 2, 3) else y)
            if bw * bh > 0.5 * W * H: continue
            add(x0, y0, x0 + bw, y0 + bh); continue
        # text: one entry per \N line, each with its own size
        parts = re.split(r"\\N", txt); lines = []; fs = S["fs"]; fn = ""
        for part in parts:
            for tg in re.findall(r"\{([^}]*)\}", part):
                m = re.findall(r"\\fs(\d+(?:\.\d+)?)", tg)
                if m: fs = float(m[-1])
                m = re.findall(r"\\fn([^\\}]+)", tg)
                if m: fn = m[-1]
            plain = re.sub(r"\{[^}]*\}", "", part)
            if plain.strip(): lines.append((tw(plain, fs, fn), fs * 1.15))
        if not lines: continue
        if x is None:   # positioned by alignment + margins (subtitles); libass wraps a line wider than the margins allow
            ml = int(p[5]) or S["ml"]; mr = int(p[6]) or S["mr"]; mvv = int(p[7]) or S["mv"]
            avail = W - ml - mr
            lines = [(min(w, avail), h * -(-w // avail)) for w, h in lines]
        bw = max(w for w, _ in lines); bh = sum(h for _, h in lines)
        if x is None:
            x = (ml + W - mr) / 2 if an in (2, 5, 8) else (ml if an in (1, 4, 7) else W - mr)
            y = H - mvv if an in (1, 2, 3) else (mvv if an in (7, 8, 9) else H / 2)
        x0 = x - bw / 2 if an in (2, 5, 8) else (x - bw if an in (3, 6, 9) else x)
        y0 = y - bh / 2 if an in (4, 5, 6) else (y - bh if an in (1, 2, 3) else y)
        add(x0, y0, x0 + bw, y0 + bh)
    return out, W, H

def merge(bx):
    """One box per element group: same kind, same start/end time (a route bar, a caption block, a card)."""
    g = {}
    for k, t0, t1, a, b, c, d, st in bx:
        key = (k, round(t0, 2), round(t1, 2))
        if k == "subtitle": key = (k, round(t0, 2), round(t1, 2), round(a), round(b))
        if key in g:
            o = g[key]; g[key] = (k, t0, t1, min(o[3], a), min(o[4], b), max(o[5], c), max(o[6], d))
        else: g[key] = (k, t0, t1, a, b, c, d)
    # place captions are a stack of lines with slightly different start times: merge blocks of the same kind that start within 1 s
    items = sorted(g.values(), key=lambda v: (v[0], v[1])); res = []
    for v in items:
        if res and v[0] == res[-1][0] and v[0] in ("place", "route", "card", "chapter") and abs(v[1] - res[-1][1]) < 1.0:
            o = res[-1]; res[-1] = (o[0], min(o[1], v[1]), max(o[2], v[2]), min(o[3], v[3]), min(o[4], v[4]), max(o[5], v[5]), max(o[6], v[6]))
        else: res.append(v)
    return res

def collisions(path, pad=6, min_t=0.25):
    bx, W, H = boxes(path); el = merge(bx); hits = []
    ex = os.path.join(os.path.dirname(path), "layout_extra.json")   # map insets and the intro title are video layers, not ASS
    if os.path.exists(ex):
        import json
        el += [(e["kind"], e["t0"], e["t1"], *e["rect"]) for e in json.load(open(ex))]
    for i in range(len(el)):
        for j in range(i + 1, len(el)):
            A, B = el[i], el[j]
            if A[0] == B[0]: continue
            t0, t1 = max(A[1], B[1]), min(A[2], B[2])
            if t1 - t0 < min_t: continue
            ix = min(A[5], B[5]) - max(A[3], B[3]) + pad; iy = min(A[6], B[6]) - max(A[4], B[4]) + pad
            if ix > 0 and iy > 0: hits.append((t0, t1, A, B))
    return sorted(hits)

if __name__ == "__main__":
    hits = collisions(sys.argv[1])
    if "--json" in sys.argv:
        import json
        print(json.dumps({"events": len(boxes(sys.argv[1])[0]), "collisions": [{"t": a, "end": b, "first": A[0], "second": B[0]} for a, b, A, B in hits], "unknown_styles": UNKNOWN}, ensure_ascii=False))
        sys.exit(1 if hits else 0)
    fmt = lambda t: f"{int(t // 60)}:{t % 60:04.1f}"
    for t0, t1, A, B in hits:
        print(f"{fmt(t0)}-{fmt(t1)}  {A[0]} x {B[0]}   {A[0]} ({A[3]:.0f},{A[4]:.0f})-({A[5]:.0f},{A[6]:.0f})  {B[0]} ({B[3]:.0f},{B[4]:.0f})-({B[5]:.0f},{B[6]:.0f})")
    if UNKNOWN: print("unclassified styles (checked, each as its own kind):", ", ".join(f"{k} x{v}" for k, v in UNKNOWN.items()))
    print("collisions:", len(hits))
    if len(sys.argv) > 3 and hits:
        os.makedirs(sys.argv[3], exist_ok=True)
        for t0, t1, A, B in hits:
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{(t0 + t1) / 2:.2f}", "-i", sys.argv[2], "-frames:v", "1", "-vf", "scale=960:-1",
                            os.path.join(sys.argv[3], f"hit_{t0:07.1f}_{A[0]}_{B[0]}.jpg")])
    sys.exit(1 if hits else 0)
