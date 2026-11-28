# Rebuilds a rendered episode as an editable 剪映专业版 (JianyingPro) draft for hand tweaks: the cut as native clips on the
# original files, the finished mix as the default audio, muted alternative audio tracks, every caption / label / card as native
# editable text, the route-map insets and the title layer as picture layers. One-way export: 剪映 re-saves an opened draft
# encrypted (6.0+), so changes made there do not flow back into the EDL; re-export after the EDL changes and redo the tweaks.
# usage: export_jianying_draft.py <workdir>/draft_inputs.json [--name 草稿名] --drafts-dir <剪映草稿目录> [--replace]
#        [--register]   (also appends the draft to 剪映's own draft registry, backing the registry up first; off by default)
# Needs pyJianYingDraft (pip install pyJianYingDraft). Verified only as far as the draft opens and shows the tracks; font sizing,
# alpha playback of the map insets and the fit of imported media are checked in 剪映 itself, never assumed.
import argparse, json, os, re, sys, time, uuid, hashlib, subprocess
from collections import defaultdict
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from renderer_config import font_path
import pyJianYingDraft as d

def us(x): return int(round(x * 1e6))
def tr(a, dur): return d.Timerange(us(a), us(a + dur) - us(a))
def ass_time(t):
    h, m, s = t.split(":"); return int(h) * 3600 + int(m) * 60 + float(s)
def clean(raw):
    return re.sub(r"\{[^}]*\}", "", raw).replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ").strip()
def ass_colour(c):   # &HBBGGRR& -> (r, g, b) in 0..1
    h = re.sub(r"[&H]", "", c)[-6:]; b, g, r = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (r / 255, g / 255, b / 255)

def main(argv=None):
    p = argparse.ArgumentParser(description="Rebuild a rendered episode as an editable 剪映 draft (one-way hand-tweak export)")
    p.add_argument("inputs"); p.add_argument("--name"); p.add_argument("--drafts-dir", required=True, help="剪映 drafts folder (the draft location set in 剪映's settings)")
    p.add_argument("--replace", action="store_true"); p.add_argument("--register", action="store_true")
    p.add_argument("--allow-open", action="store_true", help="write even if JianyingPro.exe is running (default: refuse)")
    a = p.parse_args(argv)
    X = json.load(open(a.inputs, encoding="utf-8"))
    W, H, FPS, total = X["W"], X["H"], X["fps"], X["total"]
    name = a.name or X["name"]
    if os.name == "nt" and not a.allow_open:
        tl = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout.lower()
        if "jianyingpro.exe" in tl or "capcut.exe" in tl: sys.exit("close 剪映 before writing a draft (or pass --allow-open)")
    work = os.path.dirname(os.path.abspath(a.inputs))
    adir = os.path.join(work, "draft_assets"); os.makedirs(adir, exist_ok=True)   # generated backgrounds live with the work dir, never in source folders
    folder = d.DraftFolder(a.drafts_dir)
    script = folder.create_draft(name, W, H, FPS, allow_replace=a.replace)
    draft_dir = os.path.dirname(script.save_path)
    tracks, ends, media, text_items = {}, {}, {}, []
    def track(kind, label, mute=False):
        if label not in tracks:
            tracks[label] = script.append_track(d.TrackSpec(kind, name=label, mute=mute)); ends[label] = 0
        return tracks[label]
    def add(seg, kind, label, mute=False):
        lane, k = label, 2
        while lane in ends and seg.start < ends[lane] - 1: lane = f"{label} {k}"; k += 1   # overlapping items go to a sibling lane
        script.add_segment(seg, track(kind, lane, mute)); ends[lane] = seg.end; return seg
    def vmat(path):
        if ("v", path) not in media: media[("v", path)] = d.VideoMaterial(path)
        return media[("v", path)]
    def amat(path):
        if ("a", path) not in media: media[("a", path)] = d.AudioMaterial(path)
        return media[("a", path)]
    FONT = {"zh": font_path("msyh.ttc", "NotoSansCJKsc-Regular.otf", "NotoSansCJK-Regular.ttc"), "zhb": font_path("msyhbd.ttc", "NotoSansCJKsc-Bold.otf", "NotoSansCJK-Bold.ttc"),
            "en": font_path("arial.ttf", "DejaVuSans.ttf"), "serif": font_path("NotoSerifSC-VF.ttf", "NotoSerifCJKsc-Black.otf", "simsun.ttc")}
    try: FONT["ja"] = font_path("YuGothR.ttc", "NotoSansCJKjp-Regular.otf", "msgothic.ttc")
    except FileNotFoundError: FONT["ja"] = FONT["zh"]
    def text(txt, a0, a1, cx, cy, px, label, kind="zh", align="center", bold=False, glow=None, fade=True, anchor="center"):
        """Editable text whose box centre is (cx, cy) in pixels; anchor 'left' puts cx at the left edge of the first line."""
        if a1 - a0 < 0.05 or not txt.strip(): return None
        lines = txt.split("\n"); f = ImageFont.truetype(FONT[kind], max(8, int(px)))
        tw = max(f.getlength(l) for l in lines); th = px * 1.25 * len(lines)
        if anchor == "left": cx = cx + tw / 2
        elif anchor == "right": cx = cx - tw / 2
        if anchor == "top": cy = cy + th / 2
        if anchor == "bottom": cy = cy - th / 2
        sty = d.TextStyle(size=px / 6, bold=bold, color=(1, 1, 1), align={"left": 0, "center": 1, "right": 2}[align], auto_wrapping=False)
        shadow = d.TextShadow(alpha=0.65, color=glow or (0, 0, 0), diffuse=24 if glow else 8, distance=0 if glow else 1.5)
        seg = d.TextSegment(txt, tr(a0, a1 - a0), style=sty, clip_settings=d.ClipSettings(transform_x=(cx - W / 2) / (W / 2), transform_y=(H / 2 - cy) / (H / 2)),
                            border=d.TextBorder(width=6 if label.startswith("字幕") else 3), shadow=shadow)
        if fade and a1 - a0 > 0.7:
            for off, v in ((0, 0), (0.3, 1), (a1 - a0 - 0.3, 1), (a1 - a0, 0)): seg.add_keyframe(d.KeyframeProperty.alpha, us(off), v)
        add(seg, d.TrackType.text, label); text_items.append((seg.material_id, FONT[kind])); return seg
    # 1 picture: the cut on the original files (or the blurred working copies the render used)
    for s in X["shots"]:
        src = s["source"]; m = vmat(src); avail = m.duration / 1e6 - s["in"]
        add(d.VideoSegment(m, tr(s["start"], s["dur"]), source_timerange=tr(s["in"], min(s["dur"], max(0.04, avail))), volume=0), d.TrackType.video, "01 画面｜原文件")
    # 2 sound: the finished mix plays; the parts stay muted for remixing
    mixm = amat(X["mix"]); mixL = min(total, mixm.duration / 1e6)   # the mix can be a few frames shorter than the picture
    add(d.AudioSegment(mixm, tr(0, mixL), source_timerange=tr(0, mixL), volume=1), d.TrackType.audio, "02 成片混音｜默认播放")
    for s in X["shots"]:   # camera sound of each shot as its own wav (pyJianYingDraft refuses audio materials that carry a video stream)
        if s["mode"] == "mute" or s["vol"] <= 0: continue
        if not subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", s["source"]], capture_output=True, text=True).stdout.strip(): continue
        wav = os.path.join(adir, "live_" + hashlib.md5(f"{s['source']}|{s['in']}|{s['dur']}".encode()).hexdigest()[:10] + ".wav")
        if not os.path.exists(wav): subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(s["in"]), "-t", str(s["dur"]), "-i", s["source"], "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", wav], check=True)
        m = amat(wav); L = min(s["dur"], m.duration / 1e6)
        if L > 0.05: add(d.AudioSegment(m, tr(s["start"], L), source_timerange=tr(0, L), volume=s["vol"]), d.TrackType.audio, "03 现场声｜静音备选", True)
    for t0, mp3, dur in X["vo"]:
        m = amat(mp3); L = min(dur, m.duration / 1e6, total - t0)
        add(d.AudioSegment(m, tr(t0, L), source_timerange=tr(0, L), volume=1.25), d.TrackType.audio, "04 AI旁白｜静音备选", True)
    mus = amat(X["music"]); md = mus.duration / 1e6; cur = 0.0
    while cur < total - 0.01:
        L = min(md, total - cur); seg = d.AudioSegment(mus, tr(cur, L), source_timerange=tr(0, L), volume=0.22)
        if cur == 0: seg.add_fade(us(1.5), 0)
        if cur + L >= total - 0.01: seg.add_fade(0, us(min(4, L)))
        add(seg, d.TrackType.audio, "05 配乐｜静音备选", True); cur += L
    for t0, f, g in X["sfx"]:
        m = amat(os.path.join(X["assets"], f)); L = min(m.duration / 1e6, total - t0)
        if L > 0.05: add(d.AudioSegment(m, tr(t0, L), source_timerange=tr(0, L), volume=g), d.TrackType.audio, "06 音效｜静音备选", True)
    # 3 picture layers: route-map insets (alpha MOV, top-left 580x390 at 28,28) and the title layer
    for mp, m0, m1 in X["maps"]:
        m = vmat(mp); sc = 390 / H
        add(d.VideoSegment(m, tr(m0, min(m1 - m0, m.duration / 1e6)), source_timerange=tr(0, min(m1 - m0, m.duration / 1e6)), volume=0,
                           clip_settings=d.ClipSettings(scale_x=sc, scale_y=sc, transform_x=(28 + 290 - W / 2) / (W / 2), transform_y=(H / 2 - (28 + 195)) / (H / 2))), d.TrackType.video, "07 路线动画")
    if X.get("intro"):
        lp, i0, i1 = X["intro"]
        seg = d.VideoSegment(vmat(lp), tr(i0, i1 - i0), volume=0)
        for off, v in ((0, 0), (0.3, 0), (1.1, 1), (4.2, 1), (4.6, 0)): seg.add_keyframe(d.KeyframeProperty.alpha, us(min(off, i1 - i0)), v)
        add(seg, d.TrackType.video, "08 片头标题层")
    # 4 text: every ASS event becomes native text (shapes are skipped, glow duplicates deduplicated)
    events = []
    for l in open(X["ass"], encoding="utf-8-sig"):
        if not l.startswith("Dialogue:"): continue
        z = l.rstrip("\n").split(",", 9)
        events.append(dict(layer=int(z[0].split(":")[1]), a=ass_time(z[1]), b=ass_time(z[2]), style=z[3], ml=int(z[5] or 0), raw=z[9], plain=clean(z[9])))
    def pos_of(raw, default):
        m = re.search(r"\\move\([^,]+,[^,]+,([^,]+),([^,)]+)", raw) or re.search(r"\\pos\(([^,]+),([^,)]+)", raw)
        return (float(m.group(1)), float(m.group(2))) if m else default
    def an_of(raw, default=5):
        m = re.search(r"\\an([1-9])", raw); return int(m.group(1)) if m else default
    def fs_of(raw, default):
        m = re.findall(r"\\fs([\d.]+)", raw); return float(m[-1]) if m else default
    place_wins = []
    for e in events:   # captions: bottom centre (or centred in the right part while a place label is up), one track per language
        if e["style"] not in ("Talk", "VO"): continue
        parts = [clean(x) for x in e["raw"].split("\\N")]
        right = e["ml"] >= 760; cx = (760 + W) / 2 if right else W / 2
        sizes = [62, 40, 38]; kinds = ["zh", "en", "ja"]; labels = ["字幕｜中文", "字幕｜English", "字幕｜日本語"]
        heights = [sizes[k] * 1.25 for k in range(len(parts))]; y = H - 50 - sum(heights) - 6 * (len(parts) - 1)
        for k, part in enumerate(parts[:3]):
            text(part, e["a"], e["b"], cx, y + heights[k] / 2, sizes[k], labels[k], kinds[k], bold=(k == 0), fade=False); y += heights[k] + 6
    for e in events:   # place labels: one editable line per text, glow colour from the ASS outline
        if e["style"] != "PlaceJP" or e["layer"] != 4 or not e["plain"]: continue
        twin = next((g for g in events if g["style"] == "PlaceJP" and g["layer"] == 3 and g["a"] == e["a"] and g["plain"] == e["plain"]), None)
        glow = ass_colour(re.search(r"\\3c(&H[0-9A-Fa-f]+&)", twin["raw"]).group(1)) if twin and re.search(r"\\3c(&H[0-9A-Fa-f]+&)", twin["raw"]) else (0.16, 0.52, 1)
        x, y = pos_of(e["raw"], (70, H - 90)); px = fs_of(e["raw"], 92)
        text(e["plain"], e["a"], e["b"], x, y - px * 0.62, px, "地名卡", "serif", "left", True, glow, anchor="left"); place_wins.append((e["a"], e["b"]))
    groups = defaultdict(list)
    for e in events:
        if e["style"] == "Card" and not re.search(r"\\p[1-9]", e["raw"]) and e["plain"]: groups[(e["a"], e["b"])].append(e)
    for k, ((a0, a1), grp) in enumerate(sorted(groups.items())):   # info cards: text lines + one semi-transparent backing shape
        grp.sort(key=lambda e: pos_of(e["raw"], (0, 0))[1])
        xs = [pos_of(e["raw"], (W - 880, 60))[0] for e in grp]; ys = [pos_of(e["raw"], (0, 60))[1] for e in grp]
        f0 = ImageFont.truetype(FONT["zh"], 36); wmax = max(max(f0.getlength(l) for l in e["plain"].split("\n")) for e in grp)
        x0, y0 = min(xs) - 44, min(ys) - 24; x1, y1 = min(W - 40, max(xs) + wmax + 44), max(ys) + 36 * 1.25 * max(1, grp[-1]["plain"].count("\n") + 1) + 24
        bg = Image.new("RGBA", (W, H)); ImageDraw.Draw(bg).rounded_rectangle((x0, y0, x1, y1), radius=22, fill=(54, 64, 74, 128)); ImageDraw.Draw(bg).rectangle((x0 + 16, y0 + 24, x0 + 21, y0 + 68), fill=(255, 255, 255, 230))
        asset = os.path.join(adir, f"card_{k:02d}.png"); bg.save(asset)
        add(d.VideoSegment(vmat(asset), tr(a0, a1 - a0), volume=0), d.TrackType.video, "信息卡｜底板")
        for j, e in enumerate(grp):
            x, y = pos_of(e["raw"], (W - 880, 60)); px = fs_of(e["raw"], 46 if j == 0 else 36)
            text(e["plain"], a0, a1, x, y + px * 0.625, px, "信息卡｜标题" if j == 0 else "信息卡｜正文", "zh", "left", j == 0, anchor="left")   # ASS \an7: x,y is the top-left
    seen = set()
    for e in events:   # chapter titles, ending, signature, quotes, route-strip labels: positioned text; shapes and invisible glow layers skipped
        if e["style"] not in ("Chapter", "ChapterSub", "Ending", "Sign", "Quote", "Big", "Place", "Route") or re.search(r"\\p[1-9]", e["raw"]) or "\\1a&HFF&" in e["raw"] or not e["plain"]: continue
        key = (e["style"], round(e["a"], 2), e["plain"])
        if key in seen: continue
        seen.add(key)
        x, y = pos_of(e["raw"], (W / 2, H / 2)); an = an_of(e["raw"]); align = "left" if an in (1, 4, 7) else "right" if an in (3, 6, 9) else "center"
        base = {"Chapter": 85, "ChapterSub": 42, "Ending": 62, "Sign": 48, "Quote": 70, "Big": 120, "Place": 46, "Route": 28}[e["style"]]
        chunks = e["raw"].split("\\N"); pxs = [fs_of(c, base) for c in chunks]; txts = [clean(c) for c in chunks]
        th = sum(px * 1.25 for px in pxs); top = y if an in (7, 8, 9) else y - th if an in (1, 2, 3) else y - th / 2
        for txt, px in zip(txts, pxs):
            if txt: text(txt, e["a"], e["b"], x, top + px * 0.625, px, "进度条文字" if e["style"] == "Route" else "章节与片尾", "zh", align, e["style"] != "Route", fade=e["style"] != "Route",
                         anchor="left" if align == "left" else "right" if align == "right" else "center")
            top += px * 1.25
    # 5 serialize; bind the installed font files to every text so 剪映 does not fall back to its default face
    obj = json.loads(script.dumps())
    obj["name"] = name; obj["duration"] = us(total); obj["create_time"] = obj["update_time"] = int(time.time()); obj["canvas_config"]["ratio"] = "16:9" if W > H else "9:16"
    fonts = dict(text_items)
    for mat in obj["materials"].get("texts", []):
        fp = fonts.get(mat["id"])
        if not fp: continue
        c = json.loads(mat["content"])
        for st in c["styles"]: st["font"] = {"id": "", "path": fp}
        mat["content"] = json.dumps(c, ensure_ascii=False); mat["font_path"] = fp; mat["font_name"] = os.path.splitext(os.path.basename(fp))[0]
    for kind in ("videos", "audios"):
        for mat in obj["materials"].get(kind, []):
            if mat.get("path") and not os.path.exists(mat["path"]): sys.exit(f"missing media: {mat['path']}")
    json.dump(obj, open(script.save_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    meta_p = os.path.join(draft_dir, "draft_meta_info.json"); meta = json.load(open(meta_p, encoding="utf-8")); now = time.time_ns() // 1000
    meta.update(draft_id=obj["id"], draft_name=name, draft_fold_path=draft_dir.replace("\\", "/"), draft_root_path=a.drafts_dir, tm_duration=us(total), tm_draft_create=now, tm_draft_modified=now, draft_cover="draft_cover.jpg")
    json.dump(meta, open(meta_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if os.path.exists(X["out"]): subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "5", "-i", X["out"], "-frames:v", "1", os.path.join(draft_dir, "draft_cover.jpg")])
    if a.register and os.name == "nt":
        reg = os.path.join(os.environ.get("LOCALAPPDATA", ""), "JianyingPro", "User Data", "Projects", "com.lveditor.draft", "root_meta_info.json")
        if os.path.exists(reg):
            raw = open(reg, "rb").read(); open(reg + f".bak_{time.strftime('%Y%m%d_%H%M%S')}", "wb").write(raw); R = json.loads(raw)
            R["all_draft_store"] = [x for x in R.get("all_draft_store", []) if x.get("draft_name") != name]
            entry = dict(meta); entry["draft_cover"] = os.path.join(draft_dir, "draft_cover.jpg"); entry["draft_json_file"] = script.save_path
            R["all_draft_store"].insert(0, entry); json.dump(R, open(reg, "w", encoding="utf-8"), ensure_ascii=False, indent=1); print("registered in", reg)
    summary = dict(draft=draft_dir, tracks=len(obj["tracks"]), texts=len(obj["materials"].get("texts", [])), shots=len(X["shots"]), duration=total, native_editor_verified=False,
                   content_sha256=hashlib.sha256(open(script.save_path, "rb").read()).hexdigest())
    json.dump(summary, open(os.path.join(work, "draft_export.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False)); return 0

if __name__ == "__main__":
    raise SystemExit(main())
