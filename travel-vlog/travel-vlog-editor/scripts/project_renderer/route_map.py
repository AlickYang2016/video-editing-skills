# Animated route map inset (top-left), drawn like a Japanese travel-site map: light sea, cream land, sea names,
# every stop labelled in Japanese kanji (+ small romaji), lines coloured by transport (新幹線 blue, 在来線 grey-white
# dashes, ferry dotted, flight arc), and a marker that travels the current leg. Shown when the leg is actually ridden.
# clip(route, modes, k, out): route = stop names, modes[j] = transport of leg j -> j+1, k = index of the stop being reached.
import os, json, math, subprocess
from renderer_config import TOOLS, FONT_DIR
from PIL import Image, ImageDraw, ImageFont, ImageFilter
LAND = os.environ.get("VLOG_LAND", os.path.join(TOOLS, "data", "ne_10m_land.geojson"))
PW, PH, FPS, DUR = 580, 390, 30, 6.0
# Stop tables are project data (no real trip details in the skill). They come from VLOG_PROJECT/work/map_tables.json
# {"ll": {"<stop>": [lat, lon]}, "jp": {"<stop>": "<local spelling>"}, "via": {"<a>|<b>": [[lat, lon], ...]}, "seas": [["<sea name>", lat, lon], ...]}
# and are merged with the EDL keys map_ll / map_jp / map_via / map_seas by configure(edl). "via" lists the intermediate points of a
# leg whose straight line would cross water (coast-hugging track geometry); a leg without an entry is drawn straight (check_routes.py lists the long ones: INFO-05 wants the real line).
from renderer_config import load_json
_T = load_json("map_tables.json", {})
LL = {k: tuple(v) for k, v in _T.get("ll", {}).items()}
JP = dict(_T.get("jp", {}))
VIA = {tuple(k.split("|", 1)): [tuple(x) for x in v] for k, v in _T.get("via", {}).items()}
SEAS = [tuple(x) for x in _T.get("seas", [])]
FAR = set(_T.get("far", []))   # stops far outside the map (the flight home): drawn as an arrow at the left edge, not part of the extent
def configure(edl):
    """EDL-supplied tables override the project file; returns (stops, legs) counts."""
    LL.update({k: tuple(v) for k, v in (edl.get("map_ll") or {}).items()})
    JP.update(edl.get("map_jp") or {})
    VIA.update({tuple(k.split("|", 1)): [tuple(x) for x in v] for k, v in (edl.get("map_via") or {}).items()})
    for x in edl.get("map_seas") or []:
        if tuple(x) not in SEAS: SEAS.append(tuple(x))
    FAR.update(edl.get("map_far") or [])
    return len(LL), len(VIA)
def via(a, b):
    if (a, b) in VIA: return VIA[(a, b)]
    return list(reversed(VIA.get((b, a), [])))
MODE = {"shinkansen": ("新幹線", (31, 111, 209)), "local": ("在来線", (70, 78, 90)), "ferry": ("フェリー", (40, 150, 200)),
        "flight": ("飛行機", (200, 70, 90)), "tram": ("路面電車", (40, 140, 90)), "bus": ("バス", (130, 90, 40)), "walk": ("徒歩", (120, 120, 120)),
        "jet": ("飛行機", (200, 70, 90)), "red_train": ("電車", (230, 0, 18))}   # "jet" / "red_train": specific looks an EDL may ask for by mode name
SEA, LANDC, COAST, INK = (172, 214, 238), (244, 239, 228), (150, 178, 198), (28, 40, 58)
MODE.update(plane=("飛行機", (200, 70, 90)), train=("列車", (70, 78, 90)), car=("車", (130, 90, 40)))
ROMAJI = load_json('romanization.json', {})  # optional local spelling evidence (project data)
_land = None
def land():
    global _land
    if _land is None:
        _land = []
        for f in json.load(open(LAND, encoding="utf-8"))["features"]:
            g = f["geometry"]; polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
            for p in polys:
                ring = p[0]; xs = [c[0] for c in ring]; ys = [c[1] for c in ring]
                _land.append(((min(xs), min(ys), max(xs), max(ys)), ring))
    return _land
# Fonts: VLOG_FONT_DIR (optional) first, then the Windows font folder, then common macOS / Linux CJK fonts.
_FONT_DIRS = [d for d in (FONT_DIR, r"C:\Windows\Fonts", "/System/Library/Fonts", "/Library/Fonts",
                          "/usr/share/fonts/opentype/noto", "/usr/share/fonts/truetype/noto", "/usr/share/fonts/noto-cjk") if d]
_FALLBACK = {"msyhbd.ttc": ["NotoSansCJK-Bold.ttc", "PingFang.ttc"], "msyh.ttc": ["NotoSansCJK-Regular.ttc", "PingFang.ttc"],
             "NotoSerifSC-VF.ttf": ["NotoSerifCJK-Bold.ttc", "Songti.ttc"]}
def _font_path(name):
    for n in [name] + _FALLBACK.get(name, []):
        for d in _FONT_DIRS:
            if os.path.exists(os.path.join(d, n)): return os.path.join(d, n), n == name
    raise FileNotFoundError(f"route_map: font {name} not found (set VLOG_FONT_DIR)")
def font(sz, w="bold"):
    return ImageFont.truetype(_font_path({"bold": "msyhbd.ttc", "reg": "msyh.ttc"}[w])[0], sz)
def serif(sz):
    path, variable = _font_path("NotoSerifSC-VF.ttf"); f = ImageFont.truetype(path, sz)
    if variable: f.set_variation_by_name(b"Bold")
    return f

def extent(route):
    missing = [n for n in route if n not in LL]
    if missing: raise KeyError(f"route stops without coordinates (add them to work/map_tables.json 'll' or the EDL map_ll): {missing}")
    pts = [LL[n] for n in route if n not in FAR]
    la = [p[0] for p in pts]; lo = [p[1] for p in pts]
    cla, clo = (min(la) + max(la)) / 2, (min(lo) + max(lo)) / 2
    k = math.cos(math.radians(cla))
    span_lo = max((max(lo) - min(lo)) * 1.5, (max(la) - min(la)) * 1.6 * (PW / PH) / k, 0.08)
    return clo - span_lo / 2, clo + span_lo / 2, cla - span_lo * k * PH / PW / 2, cla + span_lo * k * PH / PW / 2

def halo_text(d, xy, txt, f, fill, halo=(255, 255, 255), w=3, anchor="la"):
    d.text(xy, txt, font=f, fill=fill, anchor=anchor, stroke_width=w, stroke_fill=halo)

def base(route, modes, avoid=()):
    x0, x1, y0, y1 = extent(route)
    P = lambda lon, lat: ((lon - x0) / (x1 - x0) * PW, (y1 - lat) / (y1 - y0) * PH)
    im = Image.new("RGBA", (PW, PH), SEA + (255,)); d = ImageDraw.Draw(im)
    for (a, b, c, e), ring in land():
        if c < x0 or a > x1 or e < y0 or b > y1: continue
        d.polygon([P(lon, lat) for lon, lat in ring], fill=LANDC + (255,), outline=COAST + (255,))
    fs = serif(20)
    placed = []
    for name, la, lo in SEAS:   # sea names only where the point is open water inside the frame, one per name
        x, y = P(lo, la)
        if name in placed or not (60 < x < PW - 80 and 40 < y < PH - 40): continue
        if im.getpixel((int(x), int(y)))[:3] != SEA: continue
        if any(math.dist((x, y), q) < 110 for q in avoid): continue
        d.text((x, y), name, font=fs, fill=(60, 120, 170, 230), anchor="mm"); placed.append(name)
    used = sorted({m for m in modes if m in MODE})   # legend (an unknown mode, TRN-05, has no legend entry)
    lx, ly = 16, PH - 18 - 24 * len(used)
    for m in used:
        name, col = MODE[m]; seg_line(d, (lx, ly + 10), (lx + 34, ly + 10), m, 1)
        halo_text(d, (lx + 42, ly), name, font(16), INK, w=2); ly += 24
    m = Image.new("L", (PW, PH), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, PW - 1, PH - 1), 20, fill=255)
    out = Image.new("RGBA", (PW + 24, PH + 24), (0, 0, 0, 0))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 0)); ImageDraw.Draw(sh).rounded_rectangle((12, 16, PW + 12, PH + 16), 22, fill=(0, 0, 0, 110))
    out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(8)))
    framed = Image.new("RGBA", (PW, PH), (0, 0, 0, 0)); framed.paste(im, (0, 0), m)
    ImageDraw.Draw(framed).rounded_rectangle((1, 1, PW - 2, PH - 2), 20, outline=(255, 255, 255, 255), width=4)
    out.alpha_composite(framed, (12, 12))
    return out, P

def vehicle(mode):
    """Small side-view icon of the vehicle (drawn facing right), RGBA."""
    mode = {'plane': 'flight', 'train': 'local'}.get(mode, mode)
    W_, H_ = 64, 30; OUT = (96, 45); im = Image.new("RGBA", (W_ * 4, H_ * 4), (0, 0, 0, 0)); d = ImageDraw.Draw(im); S = 4
    k = lambda *v: tuple(int(x * S) for x in v)
    ink = (30, 40, 55, 255)
    if mode == "shinkansen":   # N700-style: long white body, pointed nose, blue stripe
        d.polygon([k(2, 9), k(40, 9), k(60, 19), k(60, 23), k(2, 23)], fill=(250, 250, 250, 255), outline=ink, width=S)
        d.rectangle(k(2, 18, 56, 20), fill=(31, 111, 209, 255))
        for x in range(6, 36, 7): d.rectangle(k(x, 12, x + 4, 15), fill=(60, 90, 130, 255))
        d.polygon([k(44, 12), k(52, 16), k(44, 16)], fill=(60, 90, 130, 255))
    elif mode in ("local", "tram"):   # boxy commuter car
        body = (226, 110, 60, 255) if mode == "local" else (60, 150, 100, 255)
        d.rounded_rectangle(k(3, 7, 60, 24), radius=2 * S, fill=body, outline=ink, width=S)
        for x in range(8, 56, 9): d.rectangle(k(x, 10, x + 6, 15), fill=(235, 245, 255, 255))
        d.rectangle(k(3, 18, 60, 19), fill=(255, 255, 255, 255))
        if mode == "tram": d.line(k(30, 7, 26, 1) + k(26, 1, 36, 1), fill=ink, width=S)
    elif mode == "car":
        d.polygon([k(4, 18), k(13, 15), k(21, 7), k(42, 7), k(51, 15), k(60, 18), k(60, 24), k(4, 24)], fill=(70, 120, 200, 255), outline=ink, width=S)
        d.polygon([k(23, 9), k(40, 9), k(47, 15), k(17, 15)], fill=(235, 245, 255, 255))
        for x in (15, 48): d.ellipse(k(x - 4, 20, x + 4, 28), fill=ink)
    elif mode == "bus":
        d.rounded_rectangle(k(3, 6, 60, 23), radius=3 * S, fill=(70, 120, 200, 255), outline=ink, width=S)
        for x in range(8, 52, 9): d.rectangle(k(x, 9, x + 6, 14), fill=(235, 245, 255, 255))
        for x in (14, 48): d.ellipse(k(x - 4, 20, x + 4, 28), fill=ink)
    elif mode == "ferry":
        d.polygon([k(2, 16), k(62, 16), k(54, 26), k(8, 26)], fill=(250, 250, 250, 255), outline=ink, width=S)
        d.rectangle(k(14, 9, 46, 16), fill=(230, 235, 240, 255), outline=ink, width=S)
        d.rectangle(k(28, 3, 34, 9), fill=(200, 60, 60, 255)); d.line(k(4, 22, 58, 22), fill=(31, 111, 209, 255), width=S)
    elif mode == "red_train":   # red body, white window band
        d.rounded_rectangle(k(3, 7, 60, 24), radius=2 * S, fill=(230, 0, 18, 255), outline=ink, width=S)
        d.rectangle(k(3, 10, 60, 16), fill=(255, 255, 255, 255))
        for x in range(8, 56, 9): d.rectangle(k(x, 11, x + 6, 15), fill=(70, 90, 120, 255))
        for x in (9, 15, 46, 52): d.ellipse(k(x - 2, 23, x + 2, 27), fill=ink)   # bogies, not bus wheels
        d.line(k(24, 7, 28, 2) + k(28, 2, 34, 2) + k(34, 2, 30, 7), fill=ink, width=S)   # pantograph
        d.rectangle(k(54, 10, 59, 15), fill=(70, 90, 120, 255))   # cab window
    elif mode == "jet":   # side view: narrow-body twin-jet, swept tail fin, one engine under the wing
        d.rounded_rectangle(k(4, 12, 60, 19), radius=3 * S, fill=(250, 250, 250, 255), outline=ink, width=S)
        d.polygon([k(54, 12), k(62, 15), k(54, 19)], fill=(250, 250, 250, 255), outline=ink, width=S)
        d.polygon([k(4, 12), k(6, 2), k(12, 2), k(18, 12)], fill=(200, 70, 90, 255), outline=ink, width=S)
        d.polygon([k(26, 17), k(40, 17), k(30, 25), k(24, 25)], fill=(220, 225, 235, 255), outline=ink, width=S)
        d.rounded_rectangle(k(30, 20, 40, 24), radius=S, fill=(180, 185, 195, 255), outline=ink, width=S)
        for x in range(20, 52, 4): d.rectangle(k(x, 14, x + 1.5, 15.5), fill=(60, 90, 130, 255))
    elif mode == "flight":
        d.polygon([k(4, 14), k(54, 12), k(62, 15), k(54, 18), k(4, 16)], fill=(250, 250, 250, 255), outline=ink, width=S)
        d.polygon([k(24, 14), k(36, 2), k(42, 2), k(34, 14)], fill=(220, 225, 235, 255), outline=ink, width=S)
        d.polygon([k(24, 16), k(36, 28), k(42, 28), k(34, 16)], fill=(220, 225, 235, 255), outline=ink, width=S)
        d.polygon([k(4, 14), k(8, 6), k(12, 6), k(10, 14)], fill=(200, 70, 90, 255))
    else:
        d.ellipse(k(22, 5, 42, 25), fill=(255, 255, 255, 255), outline=ink, width=S)
    return im.resize(OUT, Image.LANCZOS)

def seg_line(d, a, b, mode, r):
    """Draw leg a->b up to fraction r in the style of its transport (an unknown or missing mode: a plain grey line, TRN-05)."""
    name, col = MODE.get(mode, MODE["local"])
    e = (a[0] + (b[0] - a[0]) * r, a[1] + (b[1] - a[1]) * r)
    if mode not in MODE:
        d.line([a, e], fill=(110, 118, 130, 255), width=5)
    elif mode == "shinkansen":
        d.line([a, e], fill=(255, 255, 255, 255), width=10); d.line([a, e], fill=col + (255,), width=6)
    elif mode in ("local", "train", "tram", "bus", "car", "red_train"):
        d.line([a, e], fill=col + (255,), width=7)
        L = math.dist(a, e); n = int(L // 14)
        for j in range(n):
            if j % 2: continue
            t0, t1 = j * 14 / max(L, 1), min(1, (j + 1) * 14 / max(L, 1))
            d.line([(a[0] + (e[0] - a[0]) * t0, a[1] + (e[1] - a[1]) * t0), (a[0] + (e[0] - a[0]) * t1, a[1] + (e[1] - a[1]) * t1)], fill=(255, 255, 255, 255), width=3)
    else:   # ferry / flight / walk: dotted
        L = math.dist(a, e); n = int(L // 10)
        for j in range(n + 1):
            t = j * 10 / max(L, 1); p = (a[0] + (e[0] - a[0]) * t, a[1] + (e[1] - a[1]) * t)
            d.ellipse((p[0] - 3, p[1] - 3, p[0] + 3, p[1] + 3), fill=col + (255,))

def poly_line(d, ps, mode, r):
    """Draw a polyline leg up to fraction r of its length in the style of its transport."""
    Ls = [math.dist(ps[i], ps[i + 1]) for i in range(len(ps) - 1)]; tot = sum(Ls) or 1; left = r * tot
    for i, L in enumerate(Ls):
        if left <= 0: break
        seg_line(d, ps[i], ps[i + 1], mode, min(1, left / (L or 1))); left -= L
def poly_at(ps, r):
    """Point and direction (dx, dy) at fraction r along a polyline."""
    Ls = [math.dist(ps[i], ps[i + 1]) for i in range(len(ps) - 1)]; tot = sum(Ls) or 1; left = r * tot
    for i, L in enumerate(Ls):
        if left <= L or i == len(Ls) - 1:
            u = min(1, left / (L or 1)); a, b = ps[i], ps[i + 1]
            return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u), (b[0] - a[0], b[1] - a[1])
        left -= L

def clip(route, modes, k, out):
    modes = [m if m in MODE else None for m in modes] + [None] * max(0, len(route) - 1 - len(modes))   # TRN-05: unknown -> plain line, no vehicle
    x0, x1, y0, y1 = extent(route)
    P0 = lambda lon, lat: ((lon - x0) / (x1 - x0) * PW, (y1 - lat) / (y1 - y0) * PH)
    im0, P = base(route, modes, [P0(LL[n][1], LL[n][0]) for n in route if n in LL and n not in FAR])
    pos = {}
    for n in route:
        if n in LL and n not in FAR: pos[n] = tuple(v + 12 for v in P(LL[n][1], LL[n][0]))
    # legs that retrace an earlier leg (e.g. back to the start, or local line beside the Shinkansen) run on a parallel track
    shift, drawn = [], []
    for j in range(len(route) - 1):
        a_, b_ = pos.get(route[j]), pos.get(route[j + 1])
        o = 0
        if a_ and b_:
            mid = ((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2)
            for c_, d_ in drawn:
                vx, vy = d_[0] - c_[0], d_[1] - c_[1]; L2 = vx * vx + vy * vy or 1
                u = max(0, min(1, ((mid[0] - c_[0]) * vx + (mid[1] - c_[1]) * vy) / L2))
                if math.dist(mid, (c_[0] + u * vx, c_[1] + u * vy)) < 9: o += 8
            drawn.append((a_, b_))
        shift.append(o)
    def off(j, p):
        a_, b_ = pos.get(route[j]), pos.get(route[j + 1])
        if not shift[j] or not a_ or not b_: return p
        L = math.dist(a_, b_) or 1; nx, ny = -(b_[1] - a_[1]) / L, (b_[0] - a_[0]) / L
        return (p[0] + nx * shift[j], p[1] + ny * shift[j])
    def path(j):
        a_, b_ = pos[route[j]], pos[route[j + 1]]
        mids = [tuple(v + 12 for v in P(lo, la)) for la, lo in via(route[j], route[j + 1])]
        return [off(j, q) for q in [a_] + mids + [b_]]
    for n in route:
        if n in FAR and route.index(n) > 0: pos[n] = (26, pos[route[route.index(n) - 1]][1] + 30)
    frames = os.path.splitext(out)[0] + "_f"; os.makedirs(frames, exist_ok=True)
    fl, fr = font(24), font(12, "reg")
    for f in range(int(DUR * FPS)):
        t = f / FPS
        im = im0.copy(); d = ImageDraw.Draw(im)
        for j in range(len(route) - 1):   # upcoming legs faint, travelled solid, current one grows with the marker
            a, b = pos.get(route[j]), pos.get(route[j + 1])
            if not a or not b or a == b: continue
            if j < k - 1: poly_line(d, path(j), modes[j], 1)
            elif j > k - 1: d.line(path(j), fill=(150, 160, 172, 200), width=3)
        a, b = pos.get(route[k - 1]), pos.get(route[k])
        prog = min(1, max(0, (t - 0.8) / 2.6)); prog = prog * prog * (3 - 2 * prog)
        if a and b and a != b:
            ps = path(k - 1)
            poly_line(d, ps, modes[k - 1], prog)
            (mx, my), (dx, dy) = poly_at(ps, prog)
            if modes[k - 1]:
                ic = vehicle(modes[k - 1]); ang = math.degrees(math.atan2(-dy, dx))
                if abs(ang) > 90: ic = ic.transpose(Image.FLIP_LEFT_RIGHT); ang = ang - 180 if ang > 0 else ang + 180   # keep it upright
                ic = ic.rotate(ang, expand=True, resample=Image.BICUBIC)
                sh = Image.new("RGBA", ic.size, (0, 0, 0, 0)); sh.putalpha(ic.getchannel("A").point(lambda v: v * 0.35)); sh = sh.filter(ImageFilter.GaussianBlur(2))
                im.alpha_composite(sh, (int(mx - ic.width / 2) + 2, int(my - ic.height / 2) + 3))
                im.alpha_composite(ic, (int(mx - ic.width / 2), int(my - ic.height / 2)))
                d = ImageDraw.Draw(im)
        # Station names (three stops a few pixels apart once printed their names on top of each other).
        # Dots first, then the names: the stop being reached takes the best position, the others the first free one around
        # their dot; a name that fits nowhere is left out (its dot stays).
        hit = lambda b, bs: any(b[0] < q[2] and b[2] > q[0] and b[1] < q[3] and b[3] > q[1] for q in bs)
        seen = set(); stops = []
        for j, n in enumerate(route):
            p = pos.get(n)
            if not p or n in seen: continue
            seen.add(n); cur = (n == route[k]); stops.append((j, n, p, cur))
            if cur and t > 3.4:
                ph = ((t - 3.4) % 1.1) / 1.1; rr = 10 + 18 * ph
                d.ellipse((p[0] - rr, p[1] - rr, p[0] + rr, p[1] + rr), outline=INK + (int(200 * (1 - ph)),), width=3)
        for j, n, p, cur in stops:
            r = 8 if cur else 6
            d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=(255, 255, 255, 255), outline=INK + (255,), width=3)
        boxes = []
        for j, n, p, cur in sorted(stops, key=lambda s: not s[3]):
            jp = JP.get(n, n); f2 = font(28 if cur else 22)
            ro = ROMAJI.get(n, "").upper()
            tw = max(d.textlength(jp, font=f2), d.textlength(ro, font=fr) if ro else 0) + 6
            near = [(True, -6), (False, -6), (True, 40), (False, 40)] if p[0] < PW * 0.62 else [(False, -6), (True, -6), (False, 40), (True, 40)]
            # positions further from the dot only for stops already visited: a far-off name for a stop not reached yet reads as if the place were somewhere else
            far = [(s, dy) for dy in (-54, 88, -102, 136) for s in ((True, False) if p[0] < PW * 0.62 else (False, True))] if j <= k else []
            placed = False
            for right, dy in near + far:   # first position that does not collide with a name already placed
                tx = p[0] + 14 if right else p[0] - 14; ty = p[1] + dy
                box = (tx, ty - 30, tx + tw, ty + 18) if right else (tx - tw, ty - 30, tx, ty + 18)
                inside = box[1] > 4 and box[3] < PH + 20 and box[0] > 14 and box[2] < PW + 10   # a name cut off by the frame edge is not a free position
                if inside and not hit(box, boxes): placed = True; break
            if not placed:
                if not cur: continue
                right, dy = near[0]; tx = p[0] + 14 if right else p[0] - 14; ty = p[1] + dy
                box = (tx, ty - 30, tx + tw, ty + 18) if right else (tx - tw, ty - 30, tx, ty + 18)
            boxes.append(box); anc = "ls" if right else "rs"
            if abs(dy) > 60: d.line([p, (tx + (-4 if right else 4), ty - 8)], fill=INK + (150,), width=2)   # leader line for a name moved away from its dot
            halo_text(d, (tx, ty), jp, f2, INK, w=4, anchor=anc)
            if ro: halo_text(d, (tx, ty + 16), ro, fr, (90, 100, 115), w=3, anchor=anc)
        if a and b and a != b and modes[k - 1] and math.dist(a, b) < 60:   # on a very short leg the vehicle icon never leaves the stop, so the transfer mark keeps clear of it too
            boxes.append((mx - 50, my - 24, mx + 50, my + 24))
        for j, n, p, cur in stops:   # transfer mark, after the names so that it can keep clear of them
            if 0 < j < len(route) - 1 and j - 1 < len(modes) and j < len(modes) and modes[j - 1] != modes[j] and n == route[k - 1] and t < 3.4:
                for ox, oy in ((0, 34), (0, -34), (-40, 6), (40, 6), (-40, 34), (40, 34), (0, 60), (-40, -30), (40, -30), (0, -60)):
                    box = (p[0] + ox - 22, p[1] + oy - 13, p[0] + ox + 22, p[1] + oy + 13)
                    if box[0] > 14 and box[2] < PW + 10 and box[1] > 14 and box[3] < PH + 10 and not hit(box, boxes):
                        boxes.append(box); halo_text(d, (p[0] + ox, p[1] + oy), "乗換", font(16), (200, 60, 60), w=3, anchor="mm"); break
        a_ = min(1, t / 0.35, (DUR - t) / 0.45)
        im.putalpha(im.getchannel("A").point(lambda v: int(v * a_)))
        im.save(os.path.join(frames, f"{f:04d}.png"))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", os.path.join(frames, "%04d.png"), "-c:v", "qtrle", out], check=True)
    for x in os.listdir(frames): os.remove(os.path.join(frames, x))
    os.rmdir(frames)
    return out

if __name__ == "__main__":
    import sys
    r = sys.argv[1].split(","); m = sys.argv[2].split(","); print(clip(r, m, int(sys.argv[3]), sys.argv[4]))
