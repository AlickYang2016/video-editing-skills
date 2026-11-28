# Covers in style A (same layout as the openings, no black bars; OPEN-04): the episode's first shot as the hero frame,
# full frame, with the opening title block (opening_cover.py in this folder, no "上集" line). NEW files
# "<code>_封面_系列EP_B站_A_16x9.jpg / _4x3.jpg" next to each cut; earlier covers are never touched.
# Vertical line: Japanese name for Japan; for other countries the Chinese country name.
# usage: python make_covers_A.py [code ...] [--redo]
import os, sys, csv, json, subprocess, io, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageEnhance
import ast, types
import build_series_plan as bsp
from opening_cover import make
# Project-specific title overrides remain in local JSON, never imported executable code.
from renderer_config import load_json, registry_rows
msc = types.SimpleNamespace(**{k: load_json("cover_text.json", {}).get(k, {}) for k in ("JP", "ZH", "HOOK")})
msc.rows = {r["内部代码"]: r for r in registry_rows()}
COUNTRY = load_json("cover_countries.json", {})
JAPAN = set(load_json("cover_japan_codes.json", []))
CODE_EDL = load_json("code_edl.json", {})   # internal code -> EDL name when they differ (XX_EP02 <- edl_XX1)

def folder_of(code):
    """The 成片 folder of an episode, from the render lanes (lines "edl_X.json|...|folder")."""
    stem = "edl_" + CODE_EDL.get(code, code) + ".json"
    for lf in glob.glob(os.path.join(bsp.R, "tools", "lane_*.txt")) + glob.glob(os.path.join(bsp.R, "work", "lane_*.txt")):
        for line in open(lf, encoding="utf-8"):
            p = line.strip().split("|")
            if len(p) >= 3 and os.path.basename(p[0]) == stem: return p[2]

def vertical(code, zh):
    if code in JAPAN: return msc.JP.get(zh, zh)
    return next((v for k, v in sorted(COUNTRY.items(), key=lambda kv: -len(kv[0])) if code.startswith(k)), zh)
def text(code):
    r = msc.rows[code]; e = json.load(open(os.path.join(bsp.W, bsp.EDL[code]), encoding="utf-8")); intro = e.get("intro") or {}
    zh = msc.ZH.get(code) or intro.get("zh") or r["地点"].split()[0]
    tag = f"{r['系列']} · {r['EP']}" if r["EP"] else r["系列"]
    return zh, intro.get("en") or "", msc.HOOK.get(code, ""), vertical(code, zh), tag

def save_cover(image, path):
    """Regeneration always creates a new JPEG; never replace an earlier cover."""
    stem, ext = os.path.splitext(path)
    target, version = path, 1
    while True:
        try: stream = open(target, 'xb')
        except FileExistsError:
            version += 1; target = f'{stem}_v{version}{ext}'
            continue
        try:
            with stream: image.convert('RGB').save(stream, format='JPEG', quality=93)
        except Exception:
            os.remove(target)
            raise
        return target
if __name__ == "__main__":
    only = {a for a in sys.argv[1:] if not a.startswith("--")}
    for code in bsp.EDL:
        if (only and code not in only) or code not in msc.rows: continue
        zh, en, hook, vt, tag = text(code)
        f = folder_of(code)
        if not f: print("no 成片 folder for", code); continue
        shot = bsp.first_shot(code); d = os.path.join(bsp.R, "成片", f)
        png = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(shot["in"] + 1.1), "-i", shot["src"], "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
        fr = ImageEnhance.Color(ImageEnhance.Brightness(Image.open(io.BytesIO(png)).convert("RGB")).enhance(1.08)).enhance(1.15)
        for W, H, k in ((1920, 1080, "16x9"), (1600, 1200, "4x3")):
            out = os.path.join(d, f"{code}_封面_系列EP_B站_A_{k}.jpg")
            if os.path.exists(out) and "--redo" not in sys.argv: print("exists", out); continue
            s = max(W / fr.width, H / fr.height); im = fr.resize((round(fr.width * s), round(fr.height * s)), Image.LANCZOS)
            x0, y0 = (im.width - W) // 2, (im.height - H) // 2; im = im.crop((x0, y0, x0 + W, y0 + H)).convert("RGBA")
            ov = os.path.join(bsp.W, f"_cover_ov_{k}.png"); make(ov, zh, en, hook, vt, tag, None, W, H)
            im.alpha_composite(Image.open(ov)); out = save_cover(im, out); print(code, k, out)
