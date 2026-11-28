# Renders an episode from an edit decision list (edl json).
# usage: render_p.py <edl.json> <workdir> <out.mp4> [--vertical] [--dump-lines lines.json] [--task NAME]
#        render_p.py --replay-composite recipe.json out.mp4 [--progress f]   (replay_composite.py)
# Stages: 1 shots -> seg_*.mkv (cached, 3 encodes in parallel)  2-4 subtitles / layout -> subs.ass  5 body.mkv (stream copy)
#         6 audio mix -> mix_*.wav (cached)  7 picture: every shot composited with its own subtitles / overlays -> comp_*.mkv (cached)
#         8 mux.  A changed line re-renders only the shots it touches; COMPOSITE=full keeps the one-pass graph (A/B, replay recipe).
# EDL keys used: source_dir, index_csv, assets_dir, clip_subs (clip-relative transcript), sub_fixes, translations (zh -> [en, ja]),
#   voice, episode_title, intro, cold_open_len, end_card, route, route_modes, map, romaji, place_jp, map_ll/map_jp/map_via/map_seas, chapters[...]
# Switches (every one used is listed in render_manifest.json "effects", REV-05): NO_FLASH NO_QUOTES NO_MAP NO_ZOOM NO_BEAUTY NO_STAB
#   NO_GRADE PLACE_STYLE CARD ASS_ONLY COMPOSITE=segments|full VLOG_PAR (parallel shot encodes, default 3) VLOG_ENCODER
import cuda_dlls
import sys, os, json, subprocess, asyncio, re, hashlib, threading
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import info_card, place_jp
import renderer_config as RC

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--replay-composite":
        from replay_composite import main as replay_main
        sys.exit(replay_main(sys.argv[2:]))
    edl_path, work, out_path = (os.path.abspath(a) for a in sys.argv[1:4])   # ffmpeg runs with cwd=work, so every path it gets must be absolute
    VERT = "--vertical" in sys.argv
    DUMP = sys.argv[sys.argv.index("--dump-lines") + 1] if "--dump-lines" in sys.argv else None
    os.makedirs(work, exist_ok=True)
    import qa_exports
    qa_dir = qa_exports.begin(work) if not DUMP else None
    qa_facts = []
    SWITCHES = ("NO_FLASH", "NO_QUOTES", "NO_MAP", "NO_ZOOM", "NO_BEAUTY", "NO_STAB", "NO_GRADE", "PLACE_STYLE", "CARD", "COMPOSITE", "VLOG_ENCODER")
    def _alive(pid):
        if os.name == "nt": return "python" in (subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True, errors="replace").stdout or "").lower()
        try: os.kill(int(pid), 0); return True
        except OSError: return False
    _lock = os.path.join(work, ".render.lock")   # two renders sharing one work dir once produced a cut with 6 min of picture missing
    if not DUMP and os.path.exists(_lock):
        _old = open(_lock).read().strip()
        if _old and _alive(_old):
            sys.exit(f"work dir {work} is in use by render pid {_old}; wait for it or give this render its own work dir")
    if not DUMP: open(_lock, "w").write(str(os.getpid()))
    TASK =sys.argv[sys.argv.index("--task") + 1] if "--task" in sys.argv else None
    PDIR = os.environ.get("VLOG_PROGRESS_DIR", os.path.join(work, "progress"))
    if TASK: os.makedirs(PDIR, exist_ok=True)
    import time, datetime
    T0 = time.time()
    def stage(name): print(f"[{time.time() - T0:5.0f}s] {name}", flush=True)   # where the minutes go; read with the render.log
    TID = (re.sub(r"\W+", "_", TASK) + "_" + time.strftime("%Y%m%d_%H%M%S")) if TASK else None
    META = {"name": TASK, "pid": os.getpid(), "status": "running", "started_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
    _meta_lock = threading.Lock()
    def now(): return datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    def meta(**kw):
        if not TID: return
        with _meta_lock:
            for k, v in kw.items():
                if v is None: META.pop(k, None)
                else: META[k] = v
            tmp = os.path.join(PDIR, TID + ".json.tmp")
            with open(tmp, "w", encoding="utf-8") as f: json.dump(META, f, ensure_ascii=False, indent=1)
            for _ in range(20):   # the monitor may be reading the file at that moment
                try: os.replace(tmp, os.path.join(PDIR, TID + ".json")); return
                except PermissionError: time.sleep(0.1)
    def _fail(et, ev, tb):
        meta(status="failed", completed_at=now()); sys.__excepthook__(et, ev, tb)
    sys.excepthook = _fail
    meta()
    # optional progress notifier (slack_board.py); does nothing unless you provide one.
    # Without a notifier every call is a no-op; subtitle-only runs and dumps switch it off.
    try: import slack_board
    except ImportError: slack_board = type("slack_board", (), {"start": staticmethod(lambda *a, **k: type("NoBoard", (), {"__getattr__": lambda s, n: (lambda *a, **k: None)})())})   # slack_board.py was not copied along: render without a board
    BOARD = slack_board.start((TASK or os.path.splitext(os.path.basename(out_path))[0]) + ("｜竖版" if VERT else ""),
                              [("seg", "分段编码", None), ("mix", "最终合成", None)], off=bool(DUMP or os.environ.get("ASS_ONLY")))
    edl = json.load(open(edl_path, encoding="utf-8"))
    import series_ending; SERIES = series_ending.apply_plan(edl, edl_path)   # series label, 上集, unified ending
    place_jp.configure(edl)
    ROMAJI = dict(RC.load_json("romanization.json", {})); ROMAJI.update(edl.get("romaji") or {})   # project data, never in the skill
    # per-episode story plan (travel-vlog-editor skill, storytelling.md): cold open, climax, interaction holds, ending, quotes
    _sp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(edl_path))), "story.json")
    _story = json.load(open(_sp, encoding="utf-8")) if os.path.exists(_sp) and not VERT else {}
    _st = _story.get(os.path.splitext(os.path.basename(edl_path))[0], {})
    for _k in ("climax", "holds", "ending", "quotes", "no_quotes", "logline"):
        if _k in _st and not (_k == "ending" and SERIES): edl[_k] = _st[_k]   # the series plan owns the ending now
    if _story.get("signature"): edl["signature"] = _story["signature"]
    if _st.get("cold_open"):   # 5-15 s of the episode's strongest real moment, before the title, nothing on top
        co_ = _st["cold_open"]
        edl["chapters"].insert(0, {"cold": True, "title": "", "segments": [dict({"mode": "talk", "snap": False}, **x) for x in (co_ if isinstance(co_, list) else [co_])], "vo": []})
    if _st.get("climax_shot"):   # the highlight montage must flash forward to the climax: it replaces the last 1.5 s shot
        _tc = edl["chapters"][1 if edl["chapters"][0].get("cold") else 0]
        _tc["segments"][-1] = {"i": _st["climax_shot"]["i"], "in": _st["climax_shot"]["in"], "dur": 1.5}
    src_dir = edl["source_dir"]
    index = {}
    for line in open(edl["index_csv"], encoding="utf-8-sig"):
        i, _, f = line.strip().partition(",")
        if i.isdigit(): index[int(i)] = f   # a header row or blank line is skipped (same reading as check_vad.py)
    ASSETS = edl["assets_dir"]
    W, H = (1080, 1440) if VERT else (1920, 1080)
    FPS, SR = 30, 48000
    MAXC = 13 if VERT else 18
    TC = 1 if edl["chapters"] and edl["chapters"][0].get("cold") else 0   # chapter carrying the title shot + highlight montage
    import layout_plan
    route = edl.get("route")
    ROUTE_MODES = ("plane", "car", "train", "ferry", "bus", "walk", "jet", "red_train", "local", "flight", "shinkansen", "tram")   # every mode route_map.MODE knows
    STRIP_ICON = {"red_train": "train", "local": "train", "shinkansen": "train", "tram": "train", "flight": "plane"}   # modes without their own strip icon use the nearest one
    def leg_mode(k):   # TRN-05: the known transport of leg k (1-based), or None: then the leg is a plain line without a vehicle icon
        _rm = edl.get("route_modes") or []
        return _rm[k - 1] if k - 1 < len(_rm) and _rm[k - 1] in ROUTE_MODES else None
    plain_legs = []   # TRN-05 legs drawn without a vehicle icon (mode missing or unknown); printed as a NOTE and recorded in the manifest
    if route and not VERT:   # TRN-05 no longer stops the render: an unknown leg is drawn as a neutral line and noted
        _modes = edl.get("route_modes") or []
        plain_legs = [dict(leg=k, start=route[k - 1], end=route[k], mode=_modes[k - 1] if k - 1 < len(_modes) else None)
                      for k in range(1, len(route)) if leg_mode(k) is None]
        if plain_legs:
            print("NOTE TRN-05: no known transport for leg(s) " + "; ".join(f"{x['leg']} {x['start']} -> {x['end']} ({x['mode'] or 'missing'})" for x in plain_legs)
                  + ": drawn as a plain line without a vehicle icon; say so in the delivery note", flush=True)

    def run(cmd, cwd=None):
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
        if p.returncode: raise RuntimeError(" ".join(cmd)[:300] + "\n" + p.stderr[-1500:])
        return p

    def probe_dur(f):
        return float(run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", f]).stdout.strip())

    def video_len(f):
        """SUB-06: the rendered segment's real length = its counted video frames / FPS (a source that ends early gives fewer frames)."""
        out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", f]).stdout.strip()
        if not out.isdigit() or int(out) == 0: sys.exit(f"SUB-06: cannot count the frames of {f}")
        return int(out) / FPS

    def file_hash(path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
        return h.hexdigest()

    clip_subs = json.load(open(edl["clip_subs"], encoding="utf-8")) if edl.get("clip_subs") else {}
    fix = edl.get("sub_fixes", {})
    drop_lines = set(edl.get("drop_lines", []))
    sent_fix = json.load(open(edl["sentence_fixes"], encoding="utf-8")) if os.path.exists(edl.get("sentence_fixes", "")) else {}
    def clean(txt):
        txt = txt.strip()
        if txt in sent_fix: return sent_fix[txt]
        for k2, v2 in fix.items(): txt = txt.replace(k2, v2)
        return txt.strip()

    def timed(seg):
        """Corrected text plus a char->time mapper built from the original word timestamps."""
        a, b, orig = seg[0], seg[1], seg[2].strip()
        words = seg[3] if len(seg) > 3 else []
        C = clean(orig)
        times = []
        for ws, we, w in words:
            w = w.strip()
            if not w: continue
            ws = max(ws, we - 0.4 * len(w))  # whisper stretches a word's start over the pause before it
            for k in range(len(w)):
                times.append((ws + (we - ws) * k / len(w), ws + (we - ws) * (k + 1) / len(w)))
        if not times: times = [(a + (b - a) * k / max(1, len(orig)), a + (b - a) * (k + 1) / max(1, len(orig))) for k in range(max(1, len(orig)))]
        # align corrected text to the heard text so dropped/rewritten parts don't stretch the timing
        O = "".join(w[2].strip() for w in words) if words else orig
        cmap = [None] * (len(C) + 1)
        import difflib
        blocks = difflib.SequenceMatcher(None, C, O, autojunk=False).get_matching_blocks()
        if C and sum(b_.size for b_ in blocks) < 0.5 * len(C):   # SUB-07: corrected text barely matches what was heard -> spread it evenly over the heard span
            def t0(ci): return a + (b - a) * max(0, min(ci, len(C))) / len(C)
            def t1(cj): return a + (b - a) * max(0, min(cj, len(C))) / len(C)
            return C, t0, t1
        for blk in blocks:
            for k in range(blk.size): cmap[blk.a + k] = blk.b + k
        known = [(i, o) for i, o in enumerate(cmap) if o is not None]
        def oidx(ci):
            if not known: return int(ci * len(times) / max(1, len(C)))
            lo = max([k for k in known if k[0] <= ci], default=known[0], key=lambda k: k[0])
            hi = min([k for k in known if k[0] >= ci], default=known[-1], key=lambda k: k[0])
            if hi[0] == lo[0]: return lo[1]
            return int(lo[1] + (hi[1] - lo[1]) * (ci - lo[0]) / (hi[0] - lo[0]))
        def t0(ci): return times[max(0, min(len(times) - 1, oidx(ci)))][0]
        def t1(cj): return times[max(0, min(len(times) - 1, oidx(max(0, cj - 1))))][1]
        return C, t0, t1

    def clauses(fname):
        """Clause-level pieces (split at 。！？) with word-accurate start/end: [a, b, text, t0, t1, offset]."""
        out = []
        for seg in sorted(clip_subs.get(fname, {}).get("segs", []), key=lambda x: x[0]):
            C, t0, t1 = timed(seg)
            if not C or C in drop_lines: continue
            if out and C == out[-1][6] and seg[0] - out[-1][1] < 2.5: continue   # whisper looping: same sentence again right away
            pos = 0
            for piece in re.split(r"(?<=[。！？!?])", C):
                if piece.strip():
                    i0 = pos + len(piece) - len(piece.lstrip()); i1 = pos + len(piece.rstrip())
                    out.append([t0(i0), t1(i1), piece.strip(), t0, t1, i0, C])
                pos += len(piece)
        return out

    def sentences(fname):
        return [c[:3] for c in clauses(fname)]

    # ---------- 0. snap talk segments to whole sentences ----------
    _cut_check = []
    cut_ok = []   # CUT-03 waivers: segments with "cut_ok": "<reason>" whose cut may cross a clause (printed and recorded in the manifest)
    for ch in edl["chapters"]:
        for s in ch["segments"]:
            if s.get("mode") != "talk" or s.get("snap") is False: continue
            f = s.get("src") or index[s["i"]]; clipdur = probe_dur(os.path.join(src_dir, f)) if "clipdur" not in s else s["clipdur"]
            a0, b0 = s["in"], s["in"] + s["dur"]
            for a, b, t in sentences(f):
                if a < a0 < b - 0.3:
                    if a0 - a <= 6: a0 = max(0, a - 0.15)
                    elif b + 0.1 < b0: a0 = b + 0.1              # too far back: start after that clause
                if a < b0 - 0.2 < b:
                    if b - b0 <= 8: b0 = min(clipdur, b + 0.4)
                    elif a - 0.05 > a0 + 1: b0 = a - 0.05        # too long: end before that clause
                elif a0 + 1 < a < b0 and b0 - a < 0.8: b0 = a - 0.05
            # CUT-05: a breath of at least 1.2 s after the last word before the picture moves on, unless the
            # next segment simply continues the same clip
            _segs = ch["segments"]; _nx = _segs[_segs.index(s) + 1] if _segs.index(s) + 1 < len(_segs) else None
            if not (_nx and _nx["i"] == s["i"] and _nx["in"] < b0 + 1.2):
                _last = max([b for a, b, t in sentences(f) if a < b0 and b > a0] or [0])
                if _last and b0 - _last < 1.2:
                    _next = min([a for a, b, t in sentences(f) if a > _last] or [clipdur])   # the breath never runs into the next clause (CUT-03 wins)
                    _b1 = min(clipdur, _last + 1.2, _next - 0.05)
                    if _b1 < _last + 1.2 - 1e-6: print(f"  CUT-05 breath after {_last:.1f}s cut short to {_b1 - _last:.2f}s: next clause starts at {_next:.1f}s (clip {s['i']})", flush=True)
                    b0 = max(b0, _b1)
            s["in"], s["dur"] = round(a0, 2), round(b0 - a0, 2)
            for a, b, t in sentences(f):  # self-check: report any clause still cut at either edge
                if a < a0 < b - 0.3 or a + 0.3 < b0 < b - 0.2:
                    if s.get("cut_ok"):
                        cut_ok.append(dict(i=s["i"], cut=[round(a0, 2), round(b0, 2)], clause=[round(a, 2), round(b, 2)], text=t[:40], reason=str(s["cut_ok"])))
                        print(f"  CUT-03 waived seg {s['i']} [{a0:.1f}-{b0:.1f}] crosses clause [{a:.1f}-{b:.1f}] {t[:20]} -- cut_ok: {s['cut_ok']}", flush=True)
                    else:
                        _cut_check.append(f"  CUT-CHECK seg {s['i']} [{a0:.1f}-{b0:.1f}] crosses clause [{a:.1f}-{b:.1f}] {t[:20]}")
    if _cut_check:   # CUT-03: a cut that still crosses a clause blocks the render
        print("\n".join(_cut_check)); sys.exit(f"CUT-03: {len(_cut_check)} talk cut(s) still cross a clause; fix the EDL (or give a segment \"cut_ok\": \"<reason>\") and render again")
    _coverage = qa_exports.cut_coverage(edl, index, sentences)
    print("CUT-03 coverage", _coverage['status'], json.dumps(_coverage, ensure_ascii=False), flush=True)

    # ---------- 0b. montage shots never repeat body seconds (SEL-01/02: the same picture never twice inside the opening minute; stricter here, body seconds later on are avoided too) ----------
    _body = {}; _t = sum(s["dur"] for s in edl["chapters"][TC]["segments"])
    for ch in edl["chapters"][TC + 1:]:
        for s in ch["segments"]:
            _body.setdefault(s["i"], []).append((s["in"], s["in"] + s["dur"], _t)); _t += s["dur"]
    _used = []
    for k, s in enumerate(edl["chapters"][TC]["segments"]):
        f = index[s["i"]]
        def _clash(a, d):
            b = a + d
            for x0, x1, tt in _body.get(s["i"], []):
                m = 8 if tt < 60 else 1.0   # in the first minute even nearby seconds of the same clip look like a repeat
                if x0 - m < b and a < x1 + m: return True
            return any(i == s["i"] and u0 - 8 < a + d and a < u1 + 8 for i, u0, u1 in _used)   # two montage shots of one clip: 8 s apart at least
        if _clash(s["in"], s["dur"]):
            cd = probe_dur(os.path.join(src_dir, f)); a_old = s["in"]
            cands = [x / 2 for x in range(0, int((cd - s["dur"] - 0.3) * 2) + 1) if not _clash(x / 2, s["dur"])]
            if cands:
                s["in"] = min(cands, key=lambda x: abs(x - a_old)); print(f"  MONTAGE clip {s['i']} {a_old:g}s -> {s['in']:g}s (no repeat)", flush=True)
            else:   # no free second left in this clip: take an unused window of a clip the body shows only after 90 s
                _alt = None
                for x0, x1, tt, i2 in sorted((w + (i2,) for i2, ws in _body.items() for w in ws), key=lambda w: w[2]):
                    if tt < 90 or i2 == s["i"] or any(i == i2 for i, _, _ in _used) or min(w[2] for w in _body[i2]) < 60: continue
                    cd2 = probe_dur(os.path.join(src_dir, index[i2])); s_i = s["i"]; s["i"] = i2
                    fr = [x / 2 for x in range(0, int((cd2 - s["dur"] - 0.3) * 2) + 1) if not _clash(x / 2, s["dur"])]
                    if fr: _alt = (i2, fr[len(fr) // 2]); s["i"] = s_i; break
                    s["i"] = s_i
                if _alt:
                    print(f"  MONTAGE clip {s['i']} @{a_old:g}s -> clip {_alt[0]} @{_alt[1]:g}s (clip had no free window)", flush=True)
                    s["i"], s["in"] = _alt; f = index[s["i"]]
                else: print(f"  MONTAGE-REPEAT clip {s['i']} @{a_old:g}s: no free window", flush=True)
        _used.append((s["i"], s["in"], s["in"] + s["dur"]))

    # ---------- face check for beauty filter ----------
    def has_face(lrf, a, d):
        import cv2
        det = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        for k in range(3):
            t = a + d * (k + 0.5) / 3
            raw = subprocess.run(["ffmpeg", "-v", "quiet", "-ss", f"{t:.2f}", "-i", lrf, "-frames:v", "1", "-vf", "scale=640:360,format=gray",
                                  "-f", "rawvideo", "-"], capture_output=True).stdout
            if len(raw) < 640 * 360: continue
            img = np.frombuffer(raw[:640 * 360], np.uint8).reshape(360, 640)
            faces = det.detectMultiScale(img, 1.15, 6, minSize=(48, 48))
            if len(faces): return True
        return False

    # ---------- 1. cut segments ----------
    # Automatic picture effects, on by default (GRADE-01 / BEAUTY-01 / STAB-01 in series-style.md); NO_GRADE / NO_BEAUTY / NO_STAB turn them off.
    grade = "" if os.environ.get("NO_GRADE") else "eq=contrast=1.06:saturation=1.18:brightness=0.01,unsharp=5:5:0.4"
    beauty = ("format=yuv444p,split=3[bA][bB][bC];[bB]bilateral=sigmaS=14:sigmaR=0.10:planes=7,eq=brightness=0.03:gamma=1.05[bS];"   # skin-masked smoothing
              "[bC]geq=lum='if(between(cb(X,Y),80,125)*between(cr(X,Y),135,175),255,0)':cb=128:cr=128,format=gray,gblur=sigma=6[bM];[bA][bS][bM]maskedmerge,format=yuv420p")
    vf_base = f"scale=-2:{H},crop={W}:{H}" if VERT else f"scale={W}:{H}"
    STAB_VF = "smoothing=12:zoom=4:optzoom=0"
    segs = []
    meta(completed_units=0, total_units=sum(len(ch["segments"]) for ch in edl["chapters"]))
    dec_path = os.path.join(work, "decisions.json")   # cached face / shake decisions so re-renders only redo subtitles and mix
    decisions = json.load(open(dec_path, encoding="utf-8")) if os.path.exists(dec_path) else {}
    jobs = []   # (segment record, encode plan or None when the cached file exists)
    for ci, ch in enumerate(edl["chapters"]):
        for si, s in enumerate(ch["segments"]):
            fname = index.get(s["i"], os.path.basename(s.get("src", ""))); src = s.get("src") or os.path.join(src_dir, fname)   # "src": a privacy-blurred working copy (same timeline)
            mode = "mute" if ci == TC else s.get("mode", "ambient")   # opening montage: picture only, music carries it (no cut-off speech)
            dk = f"{s['i']}_{s['in']}_{s['dur']}"
            face = False if os.environ.get("NO_BEAUTY") else s.get("beauty")
            if face is None and not DUMP:
                face = decisions.get(dk + "_face")
                if face is None: face = decisions[dk + "_face"] = has_face(src, s["in"], s["dur"])
            stab = False if os.environ.get("NO_STAB") else s.get("stab")
            if stab is None and not DUMP:   # stabilize handheld jitter; skip train windows etc. (score > 4 is scenery motion, not shake)
                stab = decisions.get(dk + "_stab")
                if stab is None:
                    from shake import shake_score
                    stab = decisions[dk + "_stab"] = 1.2 < shake_score(src, s["in"], s["dur"]) < 4
                json.dump(decisions, open(dec_path, "w", encoding="utf-8"))
            ov = s.get("overlay")  # {"img": path, "t": start in seg, "d": seconds}
            nf = max(1, round(s["dur"] * FPS)); exact = nf / FPS
            vf = f"{vf_base},fps={FPS}," + (beauty + "," if face else "") + grade
            vf = vf.rstrip(",")
            if si == 0: vf += ",fade=t=in:st=0:d=0.35"   # chapter opens from black (CUT-07 exception)
            vol = {"talk": 1.0, "mute": 0.0}.get(mode, s.get("vol", 0.3))
            comp = "" if mode == "talk" else ",acompressor=threshold=0.05:ratio=6:attack=5:release=200,alimiter=limit=0.25"
            # cache identity: everything that changes the pixels or the sound of this piece, plus the source file's size/mtime.
            # The old key (no settings, no source stat) is migrated once so existing caches are kept, not rebuilt.
            okey = (hashlib.md5(json.dumps(ov, sort_keys=True).encode()).hexdigest()[:6] + "w") if ov else ""
            old_key = f"{s['i']}_{s['in']}_{s['dur']}_{mode}{s.get('vol','')}v2_{si == 0}_{bool(face)}{'b2' if face else ''}{'_s' if stab else ''}{okey}{'_b' if s.get('src') else ''}{series_ending.src_key(s)}{'_v' if VERT else ''}"
            fp = RC.fingerprint(s["i"], s["in"], s["dur"], mode, vol, comp, vf, bool(stab), STAB_VF if stab else "", ov, src, W, H, FPS, SR, RC.ENC_ARGS, VERT, files=[src] + ([ov["img"]] if ov else []))
            key = f"{s['i']}_{s['in']}_{s['dur']}_{mode}_{fp}"
            o = os.path.join(work, f"seg_{key}.mkv"); old_o = os.path.join(work, f"seg_{old_key}.mkv")
            if not os.path.exists(o) and os.path.exists(old_o) and not DUMP:
                os.replace(old_o, o); print("  cache migrated:", os.path.basename(old_o), "->", os.path.basename(o), flush=True)
                if os.path.exists(os.path.join(work, f"stab_{old_key}.trf")): os.replace(os.path.join(work, f"stab_{old_key}.trf"), os.path.join(work, f"stab_{key}.trf"))
            rec = {"file": o, "dur": exact, "nf": nf, "ch": ci, "mode": mode, "fname": fname, "in": s["in"], "face": face, "ov": ov, "dn": s.get("dn", False),
                   "nomusic": bool(s.get("nomusic")), "planned_dur": s["dur"], "plan": dict(s), "key": key}
            plan = None
            if not os.path.exists(o) and not DUMP:
                plan = dict(src=src, stab=stab, vf=vf, ov=ov, vol=vol, comp=comp, nf=nf, exact=exact, s=s, key=key)
            jobs.append((rec, plan))
    def encode_segment(plan):
        s, vf, key, o = plan["s"], plan["vf"], plan["key"], os.path.join(work, f"seg_{plan['key']}.mkv")
        if plan["stab"]:
            trf = f"stab_{key}.trf"
            if not os.path.exists(os.path.join(work, trf)):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(s["in"]), "-t", str(s["dur"]), "-i", plan["src"],
                                "-vf", f"vidstabdetect=shakiness=6:accuracy=12:result={trf}.part", "-f", "null", "-"], cwd=work, capture_output=True)
                os.replace(os.path.join(work, trf + ".part"), os.path.join(work, trf))
            vf = f"vidstabtransform=input={trf}:{STAB_VF},{vf}"
        ins = ["-ss", str(s["in"]), "-t", str(s["dur"]), "-i", plan["src"]]
        ov = plan["ov"]
        if ov:
            t0, d = ov.get("t", 0.3), ov.get("d", s["dur"] - 0.6)
            oh = int(H * ov.get("h", 0.36 if not VERT else 0.30))   # small corner window: never cover the vlog subject
            if VERT and ov.get("vpos") == "top": pos = f"x=(W-w)/2:y='170-max(0,{t0}+0.35-t)*{H}'"   # inset windows: top band, clear of the subject and the subtitles
            elif VERT and ov.get("vpos") == "low": pos = f"x=(W-w)/2:y='600+max(0,{t0}+0.35-t)*{H}'"   # when an info card holds the top band
            elif VERT: pos = f"x=(W-w)/2:y='(H-h)/2-80+max(0,{t0}+0.35-t)*{H}'"
            elif ov.get("pos") == "left": pos = f"x='60-max(0,{t0}+0.35-t)*{W}':y=150"   # top-left when a card holds the top-right
            else: pos = f"x='W-w-60+max(0,{t0}+0.35-t)*{W}':y=150"
            fc = (f"[0:v]{vf}[b];[1:v]scale=-2:{oh},format=rgba,pad=iw+10:ih+10:5:5:white@0.95[o];"
                  f"[b][o]overlay={pos}:enable='between(t,{t0},{t0 + d})',format=yuv420p[v]")
            ins += ["-loop", "1", "-i", ov["img"]]
            vargs = ["-filter_complex", fc, "-map", "[v]", "-map", "0:a"]
        else:
            vargs = ["-vf", vf + ",format=yuv420p"]
        run(["ffmpeg", "-v", "error", "-y", *ins, *vargs, "-af", f"aresample={SR},pan=stereo|c0=c0|c1=c1,volume={plan['vol']}{plan['comp']},apad,atrim=0:{plan['exact']}",
             "-frames:v", str(plan["nf"]), *RC.ENC_ARGS, "-c:a", "pcm_s16le", "-ar", str(SR), o + ".part.mkv"], cwd=work)
        os.replace(o + ".part.mkv", o)   # only a finished segment gets the cache name (a killed render must not leave a short file behind)
        return o
    todo = [p for _, p in jobs if p]
    if todo:
        PAR = max(1, int(os.environ.get("VLOG_PAR", "3")))   # NVENC sessions in flight; 3 is safe on a consumer GPU
        done_n = len(jobs) - len(todo); print(f"shots: {len(todo)} to encode, {done_n} cached, {PAR} in parallel", flush=True)
        with ThreadPoolExecutor(PAR) as ex:
            for _ in ex.map(encode_segment, todo):
                done_n += 1; meta(completed_units=done_n); BOARD.step("seg", done_n, len(jobs))
    for rec, _ in jobs:
        o, exact = rec["file"], rec["dur"]
        # a clip recorded without sound gives a video-only segment, the concat then drops that stretch of audio and everything
        # after it plays early. Add a silent track of the exact length.
        if not DUMP and os.path.exists(o) and not subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", o], capture_output=True, text=True).stdout.strip():
            run(["ffmpeg", "-v", "error", "-y", "-i", o, "-f", "lavfi", "-t", f"{exact:.4f}", "-i", f"anullsrc=r={SR}:cl=stereo",
                 "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "pcm_s16le", o + ".fix.mkv"], cwd=work)
            os.replace(o + ".fix.mkv", o); print("  silent track added:", os.path.basename(o), flush=True)
        if not DUMP and os.path.exists(o):
            # SUB-06: time everything after this segment from its real length, not the planned one. A clip that ends before
            # in+dur renders short; with planned lengths every later subtitle, card and label drifts late.
            real = video_len(o)
            if real < exact - 0.5 / FPS:
                print(f"  segment shorter than planned (SUB-06): {rec['fname']} in={rec['in']} planned {exact:.2f}s real {real:.2f}s", flush=True)
                if probe_dur(o) > real + 0.5 / FPS:   # audio still longer than the picture: trim once (a re-trim every run would change the file and void every cache above it)
                    run(["ffmpeg", "-v", "error", "-y", "-i", o, "-t", f"{real:.4f}", "-map", "0:v", "-map", "0:a", "-c:v", "copy", "-c:a", "pcm_s16le", o + ".trim.mkv"], cwd=work)
                    os.replace(o + ".trim.mkv", o)   # audio trimmed to the picture so both stay the same length (AUD-10)
                rec["dur"] = real; rec["nf"] = int(round(real * FPS))
        segs.append(rec)
    meta(completed_units=len(segs)); BOARD.step("seg", len(segs), len(jobs))
    print("shots ready:", len(segs), flush=True); stage("shots")
    t = 0.0
    for s in segs:
        s["start"] = t; t += s["dur"]
    total = t
    CO = min(s["start"] for s in segs if s["ch"] == TC) if TC else 0.0   # the title starts after the cold open
    board = layout_plan.Board(W, H)
    def seg_at(ref, ch=None):
        return [x for x in segs if x["fname"] == index[ref["at"]] and ("in" not in ref or abs(x["in"] - ref["in"]) < 2) and (x["ch"] == ch if ch is not None else x["ch"] > TC)]   # never the cold open / montage copy
    if edl.get("climax"):   # one climax segment: slower, natural sound, no cards / labels / maps over it
        for x in seg_at(edl["climax"])[:1]: board.zones.append((x["start"], x["start"] + x["dur"], "climax"))
    for hd in edl.get("holds", []):   # 3-5 s interaction holds (wishes, ema, omikuji): nothing over them
        for x in seg_at(hd)[:1]:
            a0 = x["start"] + hd.get("offset", 0); board.zones.append((a0, a0 + hd.get("dur", 4), "hold"))
    if TC: board.zones.append((0, CO, "cold open"))

    # ---------- 2. subtitles: speech ----------
    def chunks(txt):
        parts, cur = [], ""
        for piece in re.split(r"(?<=[，。,！？!?、；])", txt):
            if len(cur) + len(piece) > MAXC and cur: parts.append(cur); cur = ""
            cur += piece
            while len(cur) > MAXC + 4:
                cut = MAXC
                while 0 < cut < len(cur) and re.match(r"[A-Za-z0-9 ]", cur[cut - 1]) and re.match(r"[A-Za-z0-9 ]", cur[cut]): cut -= 1
                if cut == 0: cut = MAXC
                parts.append(cur[:cut]); cur = cur[cut:]
        if cur: parts.append(cur)
        return [re.sub(r"[，。,\.、；]+$", "", x).strip() for x in parts if x.strip(" ，。,")]
    subs = []  # (start, end, zh, style)
    clipkey = {}
    for s in segs:
        if s["mode"] != "talk": continue
        for a, b, txt, t0, t1, off, _ in clauses(s["fname"]):
            if min(b, s["in"] + s["dur"]) - max(a, s["in"]) < 0.3: continue
            # time each display chunk from the word timestamps of the characters it covers
            p = 0
            for x in chunks(txt):
                i0 = txt.find(x, p); i0 = p if i0 < 0 else i0; i1 = i0 + len(x); p = i1
                ca, cb = t0(off + i0), t1(off + i1)
                ca, cb = max(ca, s["in"]), min(cb + 0.25, s["in"] + s["dur"])
                if cb - ca < 0.2: continue
                subs.append((s["start"] + ca - s["in"], s["start"] + cb - s["in"], x, "Talk"))
                clipkey[f"{s['start'] + ca - s['in']:.2f}"] = (s["fname"], ca)   # where this line lives in its source clip

    # ---------- 3. voiceover on ambient stretches ----------
    voice = edl.get("voice", "zh-CN-YunxiNeural")
    vo_items = []
    async def tts(text, path):
        import edge_tts   # online service (Microsoft Edge TTS): the narration text leaves this machine; cached per text in work/
        await edge_tts.Communicate(text, voice, rate="+8%").save(path)
    for ci, ch in enumerate(edl["chapters"]):
        wins = []
        for s in segs:
            if s["ch"] != ci: continue
            if s["mode"] == "talk": wins.append(None); continue
            if wins and wins[-1] is not None and abs(wins[-1][1] - s["start"]) < 0.01: wins[-1][1] = s["start"] + s["dur"]
            else: wins.append([s["start"], s["start"] + s["dur"]])
        wins = [w for w in wins if w]
        cw = 0; ct = wins[0][0] + 0.6 if wins else 0
        for item in ch.get("vo", []):
            text = item["text"] if isinstance(item, dict) else item
            mp3 = os.path.join(work, "vo_" + hashlib.md5((voice + text).encode()).hexdigest()[:10] + ".mp3")
            if not os.path.exists(mp3): asyncio.run(tts(text, mp3))
            d = probe_dur(mp3)
            if isinstance(item, dict) and "at" in item:   # pin VO to the start of a given clip in this chapter
                tgt = [x for x in segs if x["ch"] == ci and x["fname"] == index[item["at"]] and ("in" not in item or abs(x["in"] - item["in"]) < 2)]
                if tgt:
                    ct = tgt[0]["start"] + item.get("offset", 0.4)
                    cw = next((k for k, w in enumerate(wins) if w[0] - 0.01 <= ct <= w[1]), cw)
            while cw < len(wins) and ct + d > wins[cw][1] + 0.3:
                cw += 1
                if cw < len(wins): ct = wins[cw][0] + 0.3
            if cw >= len(wins):
                print("  VO skipped (no room):", text[:20]); continue
            vo_items.append((ct, mp3, d))
            ps = chunks(text); tot = sum(len(x) for x in ps); tt = ct
            for x in ps:
                pd = d * len(x) / tot
                subs.append((tt, tt + pd, x, "VO")); tt += pd
            ct += d + 0.5
    subs.sort(key=lambda x: x[0])
    talk_spans = [(x["start"], x["start"] + x["dur"]) for x in segs if x["mode"] == "talk"]
    vs = sorted(vo_items)
    for k, (t0, _, d) in enumerate(vs):  # self-check: VO must not overlap other VO or talking
        if k + 1 < len(vs) and t0 + d > vs[k + 1][0]: print(f"  VO-OVERLAP vo at {t0:.1f}s runs into next vo")
        if any(min(t0 + d, b) - max(t0, a) > 0.2 for a, b in talk_spans): print(f"  VO-OVER-TALK vo at {t0:.1f}s")
    for k in range(len(subs) - 1):
        if subs[k][1] > subs[k + 1][0] - 0.02:
            subs[k] = (subs[k][0], max(subs[k][0] + 0.3, subs[k + 1][0] - 0.02), subs[k][2], subs[k][3])
    print("subs", len(subs), "vo", len(vo_items), flush=True); stage("subtitles")

    if DUMP and DUMP.endswith("_sent.json"):
        used = []
        for s in segs:
            if s["mode"] != "talk": continue
            for seg in sorted(clip_subs.get(s["fname"], {}).get("segs", []), key=lambda x: x[0]):
                a, b, t0 = seg[:3]
                if min(b, s["in"] + s["dur"]) - max(a, s["in"]) > 0.3: used.append(t0.strip())
        old = json.load(open(DUMP, encoding="utf-8")) if os.path.exists(DUMP) else {}
        old.update({u: sent_fix.get(u, u) for u in used if u not in old})
        json.dump(old, open(DUMP, "w", encoding="utf-8"), ensure_ascii=False, indent=1); print("sentences", len(used)); sys.exit()
    if DUMP:
        tr =json.load(open(edl["translations"], encoding="utf-8")) if os.path.exists(edl.get("translations", "")) else {}
        lines = sorted({x[2] for x in subs} | {c.get("title", "") for c in edl["chapters"]} | {c.get("subtitle", "") for c in edl["chapters"]} - {""})
        json.dump({l: tr.get(l, ["", ""]) for l in lines}, open(DUMP, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("dumped", len(lines), "missing", sum(1 for l in lines if l not in tr)); sys.exit()

    # ---------- 4. ASS ----------
    tr = json.load(open(edl["translations"], encoding="utf-8")) if edl.get("translations") else {}
    def tri(zh, small=40, small_ja=36):
        en, ja = tr.get(zh, ["", ""])
        s = zh
        if en: s += f"\\N{{\\fs{small}\\b0\\c&HE8E8E8&}}{en}"
        if ja: s += f"\\N{{\\fnYu Gothic UI\\fs{small_ja}\\b0\\c&HE8E8E8&}}{ja}"
        return s
    def ts(x):
        h = int(x // 3600); m = int(x % 3600 // 60); s = x % 60
        return f"{h}:{m:02d}:{s:05.2f}"
    mv = 50 if not VERT else 230
    ass = [f"""[Script Info]
    ScriptType: v4.00+
    PlayResX: {W}
    PlayResY: {H}
    WrapStyle: 0

    [V4+ Styles]
    Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
    Style: Talk,Microsoft YaHei,{66 if not VERT else 60},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,1,0,1,4,1,2,60,60,{mv},1
    Style: VO,Microsoft YaHei,{64 if not VERT else 58},&H00FFFFFF,&H00FFFFFF,&H00202020,&H64000000,1,0,0,0,100,100,1,0,1,4,1,2,60,60,{mv},1
    Style: Chapter,Microsoft YaHei,{100 if not VERT else 88},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,1,0,0,0,100,100,4,0,1,6,3,5,60,60,0,1
    Style: ChapterSub,Microsoft YaHei,{46 if not VERT else 42},&H00E8E8E8,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,4,0,1,3,2,5,60,60,0,1
    Style: Place,Microsoft YaHei,{52 if not VERT else 46},&H00FFFFFF,&H00FFFFFF,&H804A4036,&H804A4036,1,0,0,0,100,100,2,0,3,14,0,7,60,60,60,1
    Style: Big,Microsoft YaHei,{150 if not VERT else 104},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,1,0,0,0,100,100,6,0,1,8,4,5,60,60,0,1
    Style: Route,Microsoft YaHei,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,1,0,0,0,100,100,1,0,1,3,1,5,0,0,0,1
    Style: Info,Microsoft YaHei,{36 if not VERT else 34},&H00FFFFFF,&H00FFFFFF,&H50201810,&H50201810,0,0,0,0,100,100,1,0,3,16,0,9,60,60,60,1
    {info_card.STYLE}
    Style: PlaceJP,Noto Serif SC Black,92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,2,0,1,3,0,1,0,0,0,1
    Style: Quote,Microsoft YaHei,84,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,2,0,1,0,3,8,60,60,0,1
    Style: Ending,Microsoft YaHei,72,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,1,0,0,0,100,100,3,0,1,5,3,5,60,60,0,1
    Style: Sign,Microsoft YaHei,58,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,14,0,1,0,3,5,60,60,0,1

    [Events]
    Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
    """]
    sfx = []
    place_win = []
    _pf = {}
    def place_w(txt, fs):   # rendered width of a PlaceJP caption (Noto Serif SC Black)
        from PIL import ImageFont
        if fs not in _pf:
            _pf[fs] = ImageFont.truetype(RC.font_path("NotoSerifSC-VF.ttf", "NotoSerifCJKsc-Black.otf", "NotoSerifSC-Black.otf"), fs)
            try: _pf[fs].set_variation_by_name(b"Black")
            except OSError: pass   # a static Black face has no variation axis
        return _pf[fs].getlength(txt)
    cx, cy = W // 2, H // 2
    ep = edl["episode_title"]
    col = edl.get("cold_open_len", 12)
    intro = edl.get("intro") if not VERT else None   # cover-layout title (OPEN-04) is drawn as an image layer in step 7
    if intro:
        sfx.append((CO + 3.9, "whoosh.wav", 0.45))   # title leaves
        board.add("intro", CO, CO + 4.6, (0, 0, W, H), "title")
    else:
        ass.append(f"Dialogue: 5,{ts(0.2)},{ts(col)},Big,,0,0,0,,{{\\fad(300,400)\\t(0,400,\\fscx100\\fscy100)\\fscx60\\fscy60\\pos({cx},{cy - 60})}}{ep['main']}")
        ass.append(f"Dialogue: 5,{ts(0.6)},{ts(col)},ChapterSub,,0,0,0,,{{\\fad(500,400)\\pos({cx},{cy + (70 if not VERT else 110)})}}{ep['sub']}")
        sfx.append((0.2, "ding.wav", 0.6))
    ch_win = {}
    for ci, ch in enumerate(edl["chapters"]):
        cs_ = [s["start"] for s in segs if s["ch"] == ci]
        if cs_: ch_win[ci] = (min(cs_), max(s["start"] + s["dur"] for s in segs if s["ch"] == ci))
    # --- pass 1: fixed elements reserve their space first: chapter titles + route strip, screenshot windows, maps ---
    CHU = 120 if not VERT else 40   # chapter block a little above centre so the route strip clears 3-row subtitles
    RY = 78 if not VERT else cy - 300   # route strip is a slim line along the top
    RSPAN = W * (0.40 if not VERT else 0.84); RX0 = (W * 0.56 if not VERT else cx) - RSPAN / 2   # 40 % wide, a little right of centre
    STRIP0, STRIP1 = 0.6, 2.6   # progress strip on screen about 2 s (series-style.md)
    for ci, ch in enumerate(edl["chapters"]):
        if ci not in ch_win or not ch.get("title"): continue
        st = ch_win[ci][0]
        en_t, ja_t = tr.get(ch["title"], ["", ""]) if not VERT else ("", "")
        board.add("chapter", st + 0.2, st + 3.0, layout_plan.chapter_rect(ch["title"], en_t, ja_t, ch.get("subtitle"), W, H, CHU), ch["title"])
        if route and ch.get("stop") is not None:
            board.add("route", st + STRIP0, st + STRIP1, layout_plan.route_rect(RX0, RSPAN, RY), f"route{ci}")
    for x in segs:   # screenshot / comparison windows are baked into their segment
        ov = x.get("ov")
        if ov and not VERT:
            t0 = x["start"] + ov.get("t", 0.3)
            board.add("image", t0, t0 + ov.get("d", x["dur"] - 0.6), layout_plan.image_rect(ov["img"], H, W, ov.get("h", 0.36), ov.get("pos") == "left"), os.path.basename(ov["img"]))
    map_sched = []
    mp_cfg = edl.get("map")
    if mp_cfg and not os.environ.get("NO_MAP") and not VERT:
        import route_map; route_map.configure(edl)
        _mm = mp_cfg.get("modes") or []
        for lg in mp_cfg["legs"]:   # TRN-05 on the map inset: an unknown leg is drawn as a plain line without a vehicle (route_map.py)
            if not (0 < lg["k"] <= len(_mm) and _mm[lg["k"] - 1] in route_map.MODE):
                _md = _mm[lg["k"] - 1] if 0 < lg["k"] <= len(_mm) else None
                plain_legs.append(dict(map_leg=lg["k"], mode=_md))
                print(f"NOTE TRN-05: map leg {lg['k']} has no known transport ({_md or 'missing'}): plain line, no vehicle icon", flush=True)
        for lg in mp_cfg["legs"]:
            at = [x for x in seg_at(lg) if edl["chapters"][x["ch"]].get("title")]   # not in the cold open / montage, where the same clip may come first
            if not at: print("  MAP leg clip not found:", lg); continue
            t0 = at[0]["start"] + lg.get("offset", 0.5)
            ch_end = ch_win[at[0]["ch"]][1]
            ch_st = ch_win[at[0]["ch"]][0]
            got = board.find(t0, route_map.DUR, layout_plan.MAP_RECT, max(ch_st + 3.2, t0 - 4), max(t0, ch_end - 0.2) + route_map.DUR, step=0.2)
            if not got: print("  LAYOUT map leg skipped (no free slot):", lg); continue
            board.add("map", got[0], got[0] + route_map.DUR, layout_plan.MAP_RECT, f"map leg {lg['k']}"); map_sched.append((lg, got[0]))
    # --- pass 2: place captions (bottom-left), then guide / knowledge cards (top-right), each waiting for a free slot ---
    def place_card(lines, t0, dur, lo, hi, what):
        r = info_card.rect(lines, W, top=150 if VERT else 60, vert=VERT)
        got = board.find(t0, dur, r, lo, hi, min_dur=min(dur, 6.0))
        if not got:
            print("  LAYOUT card dropped (no free slot):", what, lines[0]); return None
        if abs(got[0] - t0) > 0.05: print(f"  LAYOUT card moved {t0:.1f} -> {got[0]:.1f}: {lines[0]}")
        board.add("card", got[0], got[0] + got[1], r, lines[0]); return got
    PLACE_DUR, PLACE_MIN = 3.5, 3.0   # place label on screen 3-4 s (series-style.md)
    shared_strips = []   # strips that were on screen together with a place label (recorded in the manifest)
    for ci, ch in enumerate(edl["chapters"]):
        if ci not in ch_win: continue
        st, ch_end = ch_win[ci]
        if ch.get("title"):
            ass.append(f"Dialogue: 4,{ts(st + 0.2)},{ts(st + 3.0)},Chapter,,0,0,0,,{{\\fad(250,350)\\move({cx - 80},{cy - CHU},{cx},{cy - CHU},0,400)}}{tri(ch['title'], 44, 40)}")
            if ch.get("subtitle"):
                ass.append(f"Dialogue: 4,{ts(st + 0.5)},{ts(st + 3.0)},ChapterSub,,0,0,0,,{{\\fad(300,350)\\pos({cx},{cy - CHU + (190 if not VERT else 210)})}}{ch['subtitle']}")
            sfx.append((max(0, st - 0.3), "whoosh.wav", 0.55))
        label_win = None
        if ch.get("place") and ci != TC and not ch.get("cold"):
            if os.environ.get("PLACE_STYLE") == "pin":
                ass.append(f"Dialogue: 3,{ts(st + 0.4)},{ts(st + 0.4 + PLACE_DUR)},Place,,0,0,0,,{{\\fad(300,300)\\move(-400,60,60,60,0,350)}}📍 {ch['place']}")
                label_win = (st + 0.4, st + 0.4 + PLACE_DUR)
            else:   # Japanese-TV caption bottom-left: white Mincho kanji, coloured glow (city blue / spot red), Chinese line above if spelled differently
                jp, zh, kind = place_jp.label(ch["place"])
                gl = "&HFF9628&" if kind == "city" else "&H3C28EB&"; dk = "&H582A10&" if kind == "city" else "&H1E1478&"
                px, py = (70, H - 90) if not VERT else (60, H - 440)   # vertical: above the subtitle block
                mv = lambda x, y: f"\\an1\\fad(300,400)\\move({x - 30},{y},{x},{y},0,350)\\fax-0.12"
                # series style: Noto Serif SC Black 92, Chinese line 46; a long "city  spot" label keeps only the spot large, the city moves
                # into the small line, then it shrinks to stay left of the shifted subtitles (MarginL 760)
                fs0 = 92 if not VERT else 76; maxw = 620 if not VERT else W - 140
                lines = [(jp, fs0, px, py)]
                if place_w(jp, fs0) > maxw and "  " in jp:
                    city, spot = jp.split("  ", 1)
                    lines = [(spot, fs0, px, py)]
                    if not zh: zh = city
                lines = [(t_, min(f_, int(f_ * maxw / max(1, place_w(t_, f_)))), x_, y_) for t_, f_, x_, y_ in lines]
                if zh: lines.append((zh, min(46, int(46 * maxw / max(1, place_w(zh, 46)))), px + 8, py - lines[0][1] - 14))
                top = min(y_ - f_ - 12 for _, f_, _, y_ in lines)
                r = (px - 40, top, px + max(place_w(t_, f_) for t_, f_, _, _ in lines) + 30, py + 24)
                # PLACE-01: the label waits for the arrival shot ("place_at", chosen by GPS); it fires with the scene's first spoken
                # line when one starts within 6 s of that shot (TRN-03), else 0.4 s into the shot
                _pa = [x["start"] for x in segs if x["ch"] == ci and "place_at" in ch and x["fname"] == index[ch["place_at"]]]
                pst = _pa[0] if _pa else st
                _first = [a for a, b, _, sty in subs if sty == "Talk" and pst - 0.2 <= a < min(ch_end, pst + 6)]
                t_lab = max(pst + 0.1, min(_first) - 0.12) if _first else pst + 0.4
                got = board.find(t_lab, PLACE_DUR, r, t_lab, ch_end - 0.5, min_dur=PLACE_MIN)
                if not got: print("  LAYOUT place caption dropped:", ch["place"])
                else:
                    a0, a1 = got[0], got[0] + got[1]
                    board.add("place", a0, a1, r, ch["place"]); place_win.append((a0, a1 + 0.4)); label_win = (a0, a1)
                    for k, (txt, fs, x, y) in enumerate(lines):
                        ass.append(f"Dialogue: 3,{ts(a0)},{ts(a1)},PlaceJP,,0,0,0,,{{{mv(x, y)}\\fs{fs}\\bord{9 if k == 0 else 6}\\blur{7 if k == 0 else 5}\\3c{gl}\\1a&HFF&\\shad0}}{txt}")
                        ass.append(f"Dialogue: 4,{ts(a0)},{ts(a1)},PlaceJP,,0,0,0,,{{{mv(x, y)}\\fs{fs}\\bord{3 if k == 0 else 2}\\blur0.8\\3c{dk}\\shad3\\4c&H000000&\\4a&H90&}}{txt}")
        if route and ch.get("stop") is not None and ch.get("title") and f"route{ci}" in {x["label"] for x in board.items if x["kind"] == "route"}:
            # top progress strip: slim line, a vehicle icon rides the leg, the stop pulses on arrival, "03 / 05" counter,
            # labels 38/22 (current) and 30/17 (others)
            if label_win and label_win[0] < st + STRIP1 + 0.4 and label_win[1] > st + STRIP0:
                shared_strips.append(f"route{ci}")   # the slim top strip may share the screen with the bottom-left label (the creator's decision; TRN-03 exemption)
            k = ch["stop"]; n = len(route); span = RSPAN; x0 = RX0; ry = RY
            xs = [x0 + span * j / (n - 1) for j in range(n)]
            a0, a1 = ts(st + STRIP0), ts(st + STRIP1)
            R = "\\bord0\\shad1\\4c&H000000&\\4a&H70&"
            ass.append(f"Dialogue: 4,{a0},{a1},Route,rt{ci},0,0,0,,{{\\fad(300,400)\\an7\\pos(0,0){R}\\c&HFFFFFF&\\1a&HB0&\\p1}}m {x0:.0f} {ry - 0.75} l {x0 + span:.0f} {ry - 0.75} l {x0 + span:.0f} {ry + 0.75} l {x0:.0f} {ry + 0.75}{{\\p0}}")
            if k > 0:
                md = leg_mode(k)   # TRN-05: None = mode missing or unknown -> no vehicle icon, the leg line below still draws
                ico = {"plane": "m 15 0 b 15 -1.5 13 -2 11 -2 l 4 -2 l -3 -12 l -7 -12 l -4 -2 l -10 -2 l -13 -6 l -15 -6 l -13 0 l -15 6 l -13 6 l -10 2 l -4 2 l -7 12 l -3 12 l 4 2 l 11 2 b 13 2 15 1.5 15 0",
                       "car": "m -15 4 l -15 -1 b -15 -3 -13 -3 -11 -4 l -6 -9 l 6 -9 l 10 -4 l 14 -3 b 15 -3 15 -2 15 -1 l 15 4 l 11 4 b 11 1 6 1 6 4 l -6 4 b -6 1 -11 1 -11 4 l -15 4 m -11 5 b -11 8 -6 8 -6 5 b -6 2 -11 2 -11 5 m 6 5 b 6 8 11 8 11 5 b 11 2 6 2 6 5",
                       "train": "m -18 5 l -18 -6 b -18 -9 -16 -10 -13 -10 l 10 -10 b 15 -10 18 -6 20 -1 l 20 5 l -18 5 m -14 -7 l -8 -7 l -8 -2 l -14 -2 l -14 -7 m -5 -7 l 1 -7 l 1 -2 l -5 -2 l -5 -7 m 4 -7 l 10 -7 b 13 -7 15 -5 16 -2 l 4 -2 l 4 -7 m -12 7 b -12 10 -8 10 -8 7 m 8 7 b 8 10 12 10 12 7",
                       "bus": "m -18 6 l -18 -8 b -18 -10 -16 -11 -14 -11 l 14 -11 b 17 -11 18 -9 18 -7 l 18 6 l -18 6 m -14 -8 l -7 -8 l -7 -3 l -14 -3 l -14 -8 m -4 -8 l 3 -8 l 3 -3 l -4 -3 l -4 -8 m 6 -8 l 15 -8 l 15 -3 l 6 -3 l 6 -8 m -12 7 b -12 11 -7 11 -7 7 m 7 7 b 7 11 12 11 12 7",
                       # side-view narrow-body jet: fuselage, swept fin, wing with one engine
                       "jet": "m -20 -2 b -20 -4 -18 -5 -15 -5 l 14 -5 b 18 -5 21 -3 22 0 b 21 2 18 2 14 2 l -15 2 b -18 2 -20 1 -20 -2 m -20 -3 l -18 -13 l -13 -13 l -9 -5 l -20 -5 m -2 1 l 7 1 l 0 9 l -4 9 l -2 1 m -1 4 l 6 4 b 7 4 7 7 6 7 l -1 7 b -2 7 -2 4 -1 4",
                       "ferry": "m -18 0 l 18 0 l 13 8 l -14 8 l -18 0 m -10 0 l -10 -7 l 6 -7 l 9 0 m -6 -5 l -2 -5 l -2 -2 l -6 -2 l -6 -5 m 1 -5 l 5 -5 l 6 -2 l 1 -2 l 1 -5",
                       "walk": "m -2 -12 b -2 -15 3 -15 3 -12 b 3 -9 -2 -9 -2 -12 m -2 -8 l 3 -8 l 4 2 l 8 12 l 4 12 l 1 4 l -3 12 l -7 12 l -3 2 l -4 -4 l -8 1 l -10 -1 l -4 -8"}.get(STRIP_ICON.get(md, md), "")
                if md: ass.append(f"Dialogue: 6,{a0},{a1},Route,rt{ci},0,0,0,,{{\\an5\\move({xs[k - 1]:.0f},{ry - 17},{xs[k]:.0f},{ry - 17},300,1100)\\fad(200,400)\\bord2\\3c&H000000&\\3a&HA0&\\shad0\\blur1\\c&HFFFFFF&\\p1}}{ico}{{\\p0}}")
                if md == "red_train":   # the train icon in red, a white band over the windows
                    ass[-1] = ass[-1].replace(r"\c&HFFFFFF&\p1", r"\c&H1200E6&\p1")
                    ass.append(f"Dialogue: 7,{a0},{a1},Route,rt{ci},0,0,0,,{{\\an5\\move({xs[k - 1]:.0f},{ry - 17},{xs[k]:.0f},{ry - 17},300,1100)\\fad(200,400)\\bord0\\shad0\\c&HFFFFFF&\\p1}}m -16 -7 l 14 -7 l 15 -3 l -16 -3{{\\p0}}")
                ass.append(f"Dialogue: 4,{a0},{a1},Route,rt{ci},0,0,0,,{{\\fad(300,400)\\an7\\pos(0,0){R}\\c&HFFFFFF&\\clip({x0:.0f},{ry - 6},{xs[k - 1]:.0f},{ry + 6})\\t(300,1100,\\clip({x0:.0f},{ry - 6},{xs[k]:.0f},{ry + 6}))\\p1}}m {x0:.0f} {ry - 1.5} l {x0 + span:.0f} {ry - 1.5} l {x0 + span:.0f} {ry + 1.5} l {x0:.0f} {ry + 1.5}{{\\p0}}")
            ass.append(f"Dialogue: 5,{a0},{a1},Route,rt{ci},0,0,0,,{{\\fad(300,400)\\an6\\pos({x0 - 34:.0f},{ry}){R}\\c&HFFFFFF&\\fnConsolas\\fs30\\fsp2}}{k + 1:02d}{{\\1a&H80&\\fs20}} / {n:02d}")
            gap = span / max(1, n - 1)
            for j, (x, name) in enumerate(zip(xs, route)):
                al = "&H00&" if j <= k else "&HA0&"
                if j == k:
                    ass.append(f"Dialogue: 5,{a0},{a1},Route,rt{ci},0,0,0,,{{\\fad(300,400)\\an5\\pos({x:.0f},{ry}){R}\\c&HFFFFFF&\\fs16\\fscx70\\fscy70\\t(1100,1400,\\fscx150\\fscy150)\\t(1400,1700,\\fscx100\\fscy100)}}●")
                else:
                    ass.append(f"Dialogue: 5,{a0},{a1},Route,rt{ci},0,0,0,,{{\\fad(300,400)\\an5\\pos({x:.0f},{ry}){R}\\c&HFFFFFF&\\1a{al}\\fs10}}●")
                ro = ROMAJI.get(name, ""); fit = gap * (1.25 if j == k else 0.9)
                fz = min(38 if j == k else 30, int(fit / max(1, len(name))))
                fr = min(22 if j == k else 17, int(fit / max(1, len(ro)) / 0.75)) if ro else 0
                pop = "\\fscx100\\fscy100\\t(1100,1300,\\fscx118\\fscy118)\\t(1300,1500,\\fscx100\\fscy100)" if j == k and k > 0 else ""
                lab = f"{{\\fad(300,400)\\an8\\pos({x:.0f},{ry + 14}){R}\\c&HFFFFFF&\\1a{al}\\fs{fz}\\b{1 if j == k else 0}{pop}}}{name}" + (f"\\N{{\\fs{fr}\\b0\\fsp2}}{ro.upper()}" if ro else "")
                ass.append(f"Dialogue: 5,{a0},{a1},Route,rt{ci},0,0,0,,{lab}")
        _card_t = []   # AUD-06: one ding per chapter, on the earliest card actually scheduled (info and notes can come in any order)
        if ch.get("info"):   # practical guide card, slides in top-right after the place pin
            lines = ch["info"]; t0, t1 = st + 3.2, min(st + 12.0, ch_end)
            at = [s2["start"] for s2 in segs if s2["ch"] == ci and "info_at" in ch and s2["fname"] == index[ch["info_at"]]]
            if at: t0 = at[0] + 0.6; t1 = t0 + 8.8   # card waits for the clip it describes (e.g. the ship, not the walk to it)
            got = place_card(lines, t0, max(6.0, t1 - t0), st, ch_end, "info")
            if got:
                qa_facts.append(qa_exports.fact(lines, got, segs, ch))
                ass += info_card.card(lines, got[0], got[0] + got[1], ts, W, top=150 if VERT else 60, vert=VERT, light=os.environ.get("CARD") == "B")
                _card_t.append(got[0])
        for nt in ch.get("notes", []):   # small knowledge card pinned to a clip (e.g. what a Kodama train is)
            at = [s2["start"] for s2 in segs if s2["ch"] == ci and s2["fname"] == index[nt["at"]] and ("in" not in nt or abs(s2["in"] - nt["in"]) < 2)]
            if at:
                t0 = at[0] + nt.get("offset", 0.5)
                got = place_card(nt["lines"], t0, nt.get("dur", 8), st, ch_end, "note")
                if got:
                    qa_facts.append(qa_exports.fact(nt["lines"], got, segs, nt))
                    ass += info_card.card(nt["lines"], got[0], got[0] + got[1], ts, W, top=150 if VERT else 60, vert=VERT)
                    _card_t.append(got[0])
        if _card_t: sfx.append((min(_card_t), "ding.wav", 0.25))   # cards are not rationed (INFO-02), so never one ding per card
    retime = json.load(open(edl["retime"], encoding="utf-8")) if os.path.exists(edl.get("retime", "")) and not VERT else {}
    if CO and retime: retime = {f"{float(k2) + CO:.2f}": [v2[0] + CO, v2[1] + CO] for k2, v2 in retime.items()}
    _rk = {round(float(k2), 2): k2 for k2 in retime}
    def rkey(a):   # tolerant lookup: a shifted float can round to the neighbouring hundredth
        for d2 in (0, 0.01, -0.01):
            k2 = _rk.get(round(a + d2, 2))
            if k2: return k2
        return None
    if VERT and os.path.exists(edl.get("retime_v", "")): retime = json.load(open(edl["retime_v"], encoding="utf-8"))
    rclip = {}
    if os.path.exists(edl.get("retime_clip", "")) and not VERT:
        for k2, v2 in json.load(open(edl["retime_clip"], encoding="utf-8")).items():
            f2, c2 = k2.rsplit("@", 1); rclip[(f2, float(c2))] = v2
    final = []
    subs_order = {}
    for a, b, txt, style in subs:
        subs_order.setdefault((f"{a:.2f}", txt), len(subs_order))
        key = f"{a:.2f}"   # original start; written into the Name field so a measured retime can be matched again on the retimed video
        rk = rkey(a) if style == "Talk" else None
        if rk and abs(retime[rk][0] - a) < 10 and retime[rk][1] - retime[rk][0] < 15: a, b = retime[rk]; key = rk   # timing measured on the finished video; a jump of 10 s+ is a mis-match, ignored
        elif style == "Talk" and key in clipkey and rclip:   # clip-relative retime survives re-edits that move the line on the timeline
            fn, cat = clipkey[key]; hit = [v for (f2, c2), v in rclip.items() if f2 == fn and abs(c2 - cat) < 0.06]
            if hit and abs(hit[0][0]) < 10 and hit[0][1] - hit[0][0] < 15: a, b = a + hit[0][0], a + hit[0][1]
        maxd = 1.2 + 0.35 * len(txt)   # SUB-02: a pause inside a sentence can stretch whisper's first word; the end time stays reliable
        if style == "Talk" and b - a > maxd: a = b - maxd
        final.append([a, max(b, a + 0.3), txt, style, key])
    from collections import defaultdict
    grp = defaultdict(list)   # chunks of one sentence share a key; a retimed key must not stack them on the same start
    for x in final:
        if x[3] == "Talk" and x[4] in retime: grp[x[4]].append(x)
    for k2, xs in grp.items():
        if len(xs) < 2: continue
        a0, b0 = retime[k2]; n = sum(len(x[2]) for x in xs); c = a0
        for x in sorted(xs, key=lambda x: x[2] and subs_order.get((x[4], x[2]), 0)):
            d = (b0 - a0) * len(x[2]) / n; x[0], x[1] = c, c + d; c += d
    for x in final:   # acceptance fixes measured by listening: [text prefix, approx start, new start, new end]; longest prefix wins
        fx = [f for f in edl.get("time_fixes", []) if x[3] == "Talk" and x[2].startswith(f[0]) and abs(x[0] - f[1] - CO) < 3]
        if fx: f = max(fx, key=lambda f: len(f[0])); x[0], x[1] = f[2] + CO, f[3] + CO
    final.sort(key=lambda x: x[0])

    # ---------- 5. body ----------
    lst = os.path.join(work, "concat_v.txt" if VERT else "concat.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for s in segs: f.write("file '" + s["file"].replace("\\", "/") + "'\n")
    body_fp = RC.fingerprint([os.path.basename(s["file"]) for s in segs], files=[s["file"] for s in segs])
    body = os.path.join(work, f"body_{body_fp}{'_v' if VERT else ''}.mkv")
    if not os.path.exists(body):
        for old in [f for f in os.listdir(work) if re.match(r"body(_v)?(_[0-9a-f]{12})?(_v)?\.mkv$|body(_v)?_a.*\.wav$", f)]:
            try: os.remove(os.path.join(work, old))   # one body at a time: it is a stream copy of the cached shots (3 GB on a long episode)
            except OSError: pass
        run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", body + ".part.mkv"]); os.replace(body + ".part.mkv", body)
    else: print("body: cached", os.path.basename(body), flush=True)
    stage("body")
    # ---------- 4b. a subtitle never shows before its voice: snap Talk starts that sit in silence to the speech onset ----------
    if not DUMP:
        vad_cache = os.path.join(work, f"vad_{body_fp}.json")   # the body did not change -> neither did its speech
        if os.path.exists(vad_cache): speech = [tuple(x) for x in json.load(open(vad_cache))]
        else:
            from faster_whisper.vad import get_speech_timestamps, VadOptions
            pcm = subprocess.run(["ffmpeg", "-v", "quiet", "-i", body, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True).stdout
            au = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
            speech = [(x["start"] / 16000, x["end"] / 16000) for x in get_speech_timestamps(au, VadOptions(min_silence_duration_ms=200, speech_pad_ms=20))]
            json.dump(speech, open(vad_cache, "w"))
        moved = 0
        for x in final:
            if x[3] != "Talk": continue
            on = next((s0 for s0, s1 in speech if s1 > x[0] + 0.05), None)
            if on is not None and on - x[0] > 0.8 and on < x[1] - 0.4:   # SUB-01: VAD finds soft onsets late, so only a gap over 0.8 s means the line is early
                x[0] = on - 0.12; moved += 1
        print("subtitle starts snapped to voice:", moved, flush=True)
        # SUB-01, the other direction: word timestamps are clamped late in timed() and whisper often starts a word after the
        # first sound, so a line can appear after its voice. Pull a start back to the measured onset - 0.1 s when the voice
        # already began (up to 1 s earlier) and the previous subtitle has ended.
        early, prev_end = 0, 0.0
        for x in sorted((x for x in final if x[3] == "Talk"), key=lambda x: x[0]):
            on = next((s0 for s0, s1 in speech if s0 < x[0] < s1), None)
            if on is not None and 0.12 < x[0] - on <= 1.0:
                nx0 = max(prev_end + 0.04, on - 0.1)
                if nx0 < x[0] - 0.05: x[0] = nx0; early += 1
            prev_end = max(prev_end, x[1])
        print("subtitle starts pulled back to voice:", early, flush=True)
        lead, prev_end = 0, 0.0   # SUB-01: a line appears 0.12 s before its first word (word timestamps sit on the vowel, not the onset)
        for x in sorted((x for x in final if x[3] == "Talk"), key=lambda x: x[0]):
            nx0 = max(prev_end + 0.04, x[0] - 0.12)
            if nx0 < x[0]: x[0] = nx0; lead += 1
            prev_end = max(prev_end, x[1])
        print("subtitle starts led by 0.12 s:", lead, flush=True)
    for k in range(len(final) - 1):   # retimed lines must not overlap the next one (two lines would stack on screen)
        nxt = final[k + 1]
        if nxt[0] - final[k][0] < 0.7 and nxt[1] - (final[k][0] + 0.7) > 0.5: nxt[0] = final[k][0] + 0.7   # keep each line readable
        if final[k][1] > nxt[0] - 0.02: final[k][1] = max(final[k][0] + 0.3, nxt[0] - 0.02)
    sub_rects = []
    for a, b, txt, style, key in final:   # while a bottom-left place caption is up, centre the subtitle in the right part of the frame
        ml = 760 if not VERT and any(a < w1 and b > w0 for w0, w1 in place_win) else 0
        ass.append(f"Dialogue: 1,{ts(a)},{ts(b)},{style},{key if style == 'Talk' else ''},{ml},0,0,,{tri(txt, 44 if not VERT else 38, 40 if not VERT else 34)}")
        if not VERT:
            en_t, ja_t = tr.get(txt, ["", ""]); r = layout_plan.sub_rect(txt, en_t, ja_t, ml, W, H)
            board.add("sub", a, b, r, txt); sub_rects.append((a, b, r))
    drop_rt = {x["label"] for x in board.items if x["kind"] == "route" and board.busy(x["t0"], x["t1"], x["rect"], kinds=("sub",))}
    if drop_rt:   # a two-row narration line under the route strip: the strip gives way (the subtitle stays at the bottom)
        print("  LAYOUT route strip dropped (subtitle under it):", sorted(drop_rt))
        ass = [l for l in ass if not any(f",Route,rt{r[5:]}," in l for r in drop_rt)]
        board.items = [x for x in board.items if not (x["kind"] == "route" and x["label"] in drop_rt)]
    # ---------- 4c. anti-boredom: a pop-up of the user's own line when a minute passes with nothing new, jump zooms in long talk shots ----------
    QUOTE_KW = re.compile(r"哇|我去(?=[！!，,。]|$)|太.{0,3}了|好大|好美|好漂亮|好好看|好好吃|真的|居然|竟然|没想到|绝了|厉害|牛|天哪|离谱|腿软|吓|震撼|第一次|最后")
    quotes = []
    if not VERT and not os.environ.get("NO_QUOTES") and edl.get("quotes"):   # QUOTE-01: only lines the creator named
        ev = sorted([CO + 4.6] + [x["t0"] for x in board.items if x["kind"] in ("chapter", "card", "place", "map", "image")] + [total - 12])
        talk_lines = [x for x in final if x[3] == "Talk" and 4 <= len(x[2]) <= 15]
        for e0, e1 in zip(ev, ev[1:]):
            tgt = e0 + 45
            while tgt < e1 - 15:
                best = None
                for x in talk_lines:
                    if not (tgt - 20 <= x[0] <= tgt + 20) or x[0] < e0 + 20 or x[0] > e1 - 8: continue
                    pick = any(x[2].startswith(q) for q in edl.get("quotes", []))   # lines chosen by hand always qualify
                    if any(x[2].startswith(q) for q in edl.get("no_quotes", [])): continue
                    sc = 10 * pick + 3 * bool(QUOTE_KW.search(x[2])) + 2 * bool(re.search(r"[！？!?]", x[2])) + (1 if 5 <= len(x[2]) <= 12 else 0)
                    if pick and (not best or sc > best[0] or (sc == best[0] and abs(x[0] - tgt) < abs(best[1][0] - tgt))): best = (sc, x)
                if best:
                    x = best[1]; q0 = x[0]; q1 = min(q0 + 3.5, max(x[1] + 0.4, q0 + 2.2))
                    txt = re.sub(r"[，。,]+$", "", x[2])
                    w = layout_plan.tw(txt, 84) + 40; r = (cx - w / 2 - 20, 140, cx + w / 2 + 20, 150 + 84 * 1.3)
                    if not board.busy(q0, q1, r) and not board.in_zone(q0, q1):
                        board.add("quote", q0, q1, r, txt); quotes.append((q0, q1, txt))
                        pop = f"\\an8\\pos({cx},150)\\fad(120,260)\\fscx135\\fscy135\\t(0,200,\\fscx100\\fscy100)"
                        ass.append(f"Dialogue: 6,{ts(q0)},{ts(q1)},Quote,,0,0,0,,{{{pop}\\bord7\\blur7\\3c&HFF9628&\\1a&HFF&\\shad0}}{txt}")
                        ass.append(f"Dialogue: 7,{ts(q0)},{ts(q1)},Quote,,0,0,0,,{{{pop}\\bord2\\blur0.6\\3c&H582A10&\\shad3}}{txt}")
                        sfx.append((q0, "ding.wav", 0.18))
                        tgt = q0 + 60; continue
                tgt += 20
        print("quotes", len(quotes), flush=True)
    zoom_wins = []
    if not VERT and not os.environ.get("NO_ZOOM"):   # ZOOM-01 (series-style.md): every second sentence of a long talk shot pushes in 1/1.12
        for x in segs:
            if x["mode"] != "talk" or x["dur"] < 8 or x.get("ov"): continue
            s0, s1 = x["start"] + 1.5, x["start"] + x["dur"] - 0.5
            starts = [y[0] for y in final if y[3] == "Talk" and s0 <= y[0] <= s1]
            for k in range(1, len(starts), 2):   # every second sentence pushes in, the next one pulls back out
                z0, z1 = starts[k], (starts[k + 1] if k + 1 < len(starts) else s1)
                if z1 - z0 >= 1.5 and not board.in_zone(z0, z1): zoom_wins.append((round(z0, 2), round(z1, 2)))
        print("jump zooms", len(zoom_wins), flush=True)
    ending = edl.get("ending")
    end_card = edl.get("end_card")
    if ending:   # unified ending (series_ending.py): question -> next-episode teaser over its own footage -> channel signature
        for _l in series_ending.ass_lines(edl, total, ts, cx, cy):
            ass.append(_l); _t = _l.split(",")
            board.add("ending", sum(float(x) * m for x, m in zip(_t[1].split(":"), (3600, 60, 1))), sum(float(x) * m for x, m in zip(_t[2].split(":"), (3600, 60, 1))), (cx - 700, cy - 160, cx + 700, cy + 240), "ending")
    elif end_card:
        ass.append(f"Dialogue: 6,{ts(total - 5)},{ts(total)},Chapter,,0,0,0,,{{\\fad(400,0)\\pos({cx},{cy - 60})}}{end_card[0]}")
        ass.append(f"Dialogue: 6,{ts(total - 4.6)},{ts(total)},ChapterSub,,0,0,0,,{{\\fad(400,0)\\pos({cx},{cy + 50})}}{end_card[1]}")
    if not VERT:
        board.dump(os.path.join(work, "layout.json"))
        import check_layout
        print("layout conflicts:", check_layout.count(board.items, board.zones), flush=True)
    ass_path = os.path.join(work, "subs_v.ass" if VERT else "subs.ass")
    open(ass_path, "w", encoding="utf-8-sig").write("\n".join(ass) + "\n")
    stage("ass + layout")
    if os.environ.get("ASS_ONLY"): print("ASS only:", ass_path); sys.exit()   # layout / subtitle check without encoding

    # ---------- 5b. transitions: flash + blur where the place changes (TRN-04; timeline unchanged, subtitles stay in sync) ----------
    # (first/last-frame scene comparison retired: TRN-04 flashes only at a change of place, read from the chapters)
    cuts = []
    for k in range(1, len(segs)):
        p, q = segs[k - 1], segs[k]
        if q["ch"] == TC and p["ch"] == TC: continue                  # opening montage: 1-second cuts are the rhythm
        if p["fname"] == q["fname"] and abs(p["in"] + p["dur"] - q["in"]) < 0.1: continue   # continuous footage
        # TRN-04: flash only where the place changes, not on every scene jump
        _pl = lambda c: (edl["chapters"][c].get("place") or "").split("·")[0].strip()
        if q["ch"] != p["ch"] and _pl(q["ch"]) and _pl(p["ch"]) and _pl(q["ch"]) != _pl(p["ch"]): cuts.append(q["start"])
    print("transitions", len(cuts), flush=True)
    TR = 0.16
    if os.environ.get("NO_FLASH"): print("flash transitions off (NO_FLASH)"); cuts = []
    def flash_fx(cs):   # boxblur + brightness bump around each listed cut (absolute timeline seconds)
        if not cs: return ""
        near = "+".join(f"max(0,1-abs(t-{c:.3f})/{TR})" for c in cs)
        win = "+".join(f"between(t,{c - TR * 0.6:.3f},{c + TR * 0.6:.3f})" for c in cs)
        return f"boxblur=4:1:enable='{win}',eq=brightness='0.15*({near})':eval=frame,"
    sfx += [(max(0, c - 0.2), "whoosh.wav", 0.22) for c in cuts]

    # ---------- 6. audio mix: music sits low, drops further under speech; cached as mix_<hash>.wav ----------
    talk_ranges = [(s["start"], s["start"] + s["dur"]) for s in segs if s["mode"] == "talk"] + [(t0, t0 + d) for t0, _, d in vo_items]
    talk_ranges.sort(); merged = []
    for a, b in talk_ranges:
        if merged and a <= merged[-1][1] + 0.5: merged[-1][1] = max(merged[-1][1], b)
        else: merged.append([a, b])
    expr = "+".join(f"between(t,{a - 0.3:.2f},{b + 0.3:.2f})" for a, b in merged) or "0"
    music = os.path.join(ASSETS, edl.get("music", "music_lofi.wav"))
    open(os.path.join(work, "music_gate.txt"), "w").write(expr)
    # segments marked "nomusic" (a live performance etc.) carry their live sound with no music bed and no speech processing
    nomus = "+".join(f"between(t,{x['start'] - 0.5:.2f},{x['start'] + x['dur'] + 0.5:.2f})" for x in segs if x.get("nomusic")) or "0"
    talk_only = "+".join(f"between(t,{x['start'] - 0.2:.2f},{x['start'] + x['dur'] + 0.2:.2f})" for x in segs if x["mode"] == "talk" and not x.get("nomusic")) or "0"
    strong = "+".join(f"between(t,{x['start'] - 0.2:.2f},{x['start'] + x['dur'] + 0.2:.2f})" for x in segs if x.get("dn")) or "0"
    mix_fp = RC.fingerprint(body_fp, music, [(t0, os.path.basename(m), d) for t0, m, d in vo_items], sfx, expr, nomus, talk_only, strong, bool(edl.get("denoise_soft")), round(total, 3), SR,
                            files=[music] + [m for _, m, _ in vo_items] + [os.path.join(ASSETS, f) for _, f, _ in sfx])
    mix = os.path.join(work, f"mix_{mix_fp}.wav")
    if not os.path.exists(mix):
        for old in [f for f in os.listdir(work) if re.match(r"mix_[0-9a-f]{12}\.wav$", f)]:
            try: os.remove(os.path.join(work, old))
            except OSError: pass
        a_in = ["-reinit_filter", "0", "-i", body, "-stream_loop", "-1", "-i", music]
        filt, fx = [], []
        n = 2
        for (t0, mp3, d) in vo_items:
            a_in += ["-i", mp3]
            filt.append(f"[{n}:a]aresample={SR},pan=stereo|c0=c0|c1=c0,volume=1.25,adelay={int(t0*1000)}|{int(t0*1000)}[vo{n}]")
            fx.append(f"[vo{n}]"); n += 1
        for (t0, f, g) in sfx:
            a_in += ["-i", os.path.join(ASSETS, f)]
            filt.append(f"[{n}:a]aresample={SR},volume={g},adelay={int(t0*1000)}|{int(t0*1000)}[sx{n}]")
            fx.append(f"[sx{n}]"); n += 1
        filt.append(f"[1:a]atrim=0:{total},equalizer=f=2500:t=q:w=1.2:g=-6,volume=0.22,"
                    f"volume='if(gt({expr},0),0.28,1)':eval=frame,volume='if(gt({nomus},0),0,1)':eval=frame,afade=t=in:d=1.5,afade=t=out:st={max(0,total-4)}:d=4[mus]")
        if edl.get("denoise_soft"):   # less background noise, but keep the voice and the fun ambient sounds (AUD-01 as the renderer does it)
            # two copies of the camera track: light denoise while someone talks, stronger denoise and lower level in between;
            # segments marked dn=True (noisy restaurant etc.) get a stronger denoise on the voice too
            filt.append(f"[0:a]highpass=f=90,lowpass=f=11000,asplit=3[ca][cb][cc];"
                        f"[ca]afftdn=nr=14:nf=-38:tn=1,speechnorm=e=4:r=0.0005:l=1,volume='if(gt({talk_only},0)*not(gt({strong},0)),1,0)':eval=frame[cta];"
                        f"[cb]afftdn=nr=30:nf=-30:tn=1,volume='if(gt({talk_only},0),0,0.4)':eval=frame[ctb];"
                        f"[cc]afftdn=nr=26:nf=-28:tn=1,speechnorm=e=3:r=0.0005:l=1,volume='if(gt({talk_only},0)*gt({strong},0),1,0)':eval=frame[ctc];"
                        f"[cta][ctb][ctc]amix=inputs=3:normalize=0,acompressor=threshold=0.08:ratio=4:attack=5:release=200,alimiter=limit=0.5[orig]")
        else:
            filt.append(f"[0:a]highpass=f=80,afftdn=nr=10:nf=-40,speechnorm=e=4:r=0.0005:l=1:enable='{talk_only}',volume='if(gt({talk_only}+{nomus},0),1,0.5)':eval=frame,"
                        f"acompressor=threshold=0.08:ratio=4:attack=5:release=200,alimiter=limit=0.5[orig]")   # no sudden loud ambience
        filt.append(f"[orig][mus]{''.join(fx)}amix=inputs={2 + len(fx)}:normalize=0,loudnorm=I=-16:TP=-2:LRA=11[aout]")
        apath = os.path.join(work, "filter_a.txt")
        open(apath, "w", encoding="utf-8").write(";\n".join(filt))
        meta(completed_units=None, total_units=None, duration_seconds=round(total, 2), progress_file=(TID + ".progress") if TID else None)
        run(["ffmpeg", "-v", "error", "-y", *a_in, "-/filter_complex", apath, "-map", "[aout]", "-vn", "-c:a", "pcm_s16le", "-ar", str(SR), "-t", str(total),
             *(["-progress", os.path.join(PDIR, TID + ".progress"), "-stats_period", "2"] if TID else []), mix + ".part.wav"])
        os.replace(mix + ".part.wav", mix)
        import spike_fix   # no spot 9 dB+ louder than the surrounding 3 s: measured and tamed on the mix itself (audio only)
        print("loudness spikes tamed:", spike_fix.fix(mix, mix), flush=True)
    else: print("mix: cached", os.path.basename(mix), flush=True)
    stage("mix")

    # ---------- 7. picture: subtitles and overlays composited per shot (cached), or in one pass (COMPOSITE=full) ----------
    BOARD.done("seg"); BOARD.start("mix")
    ass_ff = ass_path.replace("\\", "/").replace(":", "\\:")
    intro_in = None
    if intro:   # title shot: the cover's title block over the first body shot (style A, opening_cover.py), fades 0.3 s in / out at 4.2 s
        import opening_cover, make_covers_A, build_series_plan as _bsp
        lp = os.path.join(work, "intro_layer.png")
        _code = next((c for c, r in _bsp.EDL.items() if os.path.basename(r) == os.path.basename(edl_path)), None)
        _zh, _en, _hook, _vt, _tag = make_covers_A.text(_code) if _code else (intro["zh"], intro["en"], intro.get("hook", ""), intro.get("vertical", ""), intro.get("tag", ""))   # an episode outside the registry carries its own title text
        opening_cover.make(lp, _zh, _en, _hook, _vt, _tag, intro.get("prev"))
        print("intro title style A", _zh, _tag, flush=True)
        intro_in = (lp, CO, CO + 4.6)
    map_in = []   # (file, absolute start) for every scheduled route-map inset
    if map_sched:
        mdir = os.path.join(work, "maps"); os.makedirs(mdir, exist_ok=True)
        for lg, t0 in map_sched:
            mp = os.path.join(mdir, hashlib.md5(json.dumps([mp_cfg["route"], mp_cfg.get("modes") or [], lg["k"], 6, route_map.via(mp_cfg["route"][lg["k"] - 1], mp_cfg["route"][lg["k"]])]).encode()).hexdigest()[:10] + ".mov")
            if not os.path.exists(mp): route_map.clip(mp_cfg["route"], mp_cfg.get("modes") or [], lg["k"], mp)
            map_in.append((mp, t0, t0 + route_map.DUR))
    ass_events = [l for l in ass if l.startswith("Dialogue:")]
    ass_head = "\n".join(l for l in ass if not l.startswith("Dialogue:"))
    def ev_time(l, k):
        h, m, s = l.split(",", 9)[k].split(":"); return int(h) * 3600 + int(m) * 60 + float(s)
    ev_span = [(ev_time(l, 1), ev_time(l, 2), l) for l in ass_events]
    def video_graph(t_lo, t_hi, inputs, zoom, cs, head_fade, tail_fade):
        """Filter graph for the picture between absolute times t_lo..t_hi. inputs: ["-i", main, ...] grows with the overlays used.
        The main stream carries absolute timestamps so every enable=/fade st= written for the whole timeline applies unchanged."""
        n = 1; filt = []
        chain = flash_fx(cs)
        if zoom: chain += f"split[za][zb];[zb]crop=iw/1.12:ih/1.12,scale={W}:{H}[zc];[za][zc]overlay=0:0:enable='" + "+".join(f"between(t,{a},{b})" for a, b in zoom) + "',"
        filt.append(f"[0:v]{chain}ass='{ass_ff}'[sv]"); cur = "sv"
        for mp, m0, m1 in map_in:
            if m1 <= t_lo or m0 >= t_hi: continue
            inputs += ["-itsoffset", f"{m0:.3f}", "-i", mp]
            filt.append(f"[{n}:v]format=rgba,setpts=PTS[mp{n}];[{cur}][mp{n}]overlay=28:28:eof_action=pass:repeatlast=0[mo{n}]"); cur = f"mo{n}"; n += 1
        if intro_in and intro_in[2] > t_lo and intro_in[1] < t_hi:
            lp, i0, i1 = intro_in
            inputs += ["-loop", "1", "-framerate", "30", "-t", f"{i1:.3f}", "-i", lp]   # the title waits for the cold open (CO s)
            filt.append(f"[{n}:v]format=rgba,fade=t=in:st={i0 + 0.3:.3f}:d=0.8:alpha=1,fade=t=out:st={i0 + 4.2:.3f}:d=0.4:alpha=1[tl]")
            filt.append(f"[{cur}][tl]overlay=0:0:eof_action=pass[t{n}]"); cur = f"t{n}"; n += 1
        fades = (",fade=t=in:st=0:d=0.8" if head_fade and intro else "") + (f",fade=t=out:st={max(0, total - 1):.3f}:d=1" if tail_fade else "")
        filt.append(f"[{cur}]{fades[1:] if fades else 'null'}[vout]")
        return filt
    def in_range(t_lo, t_hi):
        z = [(a, b) for a, b in zoom_wins if b > t_lo and a < t_hi]
        c = [c for c in cuts if t_lo - TR <= c <= t_hi + TR]
        e = [l for a, b, l in ev_span if b > t_lo - 0.05 and a < t_hi + 0.05]
        return z, c, e
    MODE_C = os.environ.get("COMPOSITE", "segments")
    video = None
    if MODE_C == "full":   # one pass over the whole body; also writes a replay recipe for render_p.py --replay-composite
        inputs = ["-reinit_filter", "0", "-i", body]
        filt = video_graph(0, total, inputs, zoom_wins, cuts, True, True)
        fpath = os.path.join(work, "filter_v.txt" if VERT else "filter.txt")
        open(fpath, "w", encoding="utf-8").write(";\n".join(filt))
        video = os.path.join(work, f"video_full_{RC.fingerprint(body_fp, file_hash(ass_path), zoom_wins, cuts, intro_in, map_in, RC.ENC_ARGS)}.mkv")
        meta(completed_units=None, total_units=None, duration_seconds=round(total, 2), progress_file=(TID + ".progress") if TID else None)
        run(["ffmpeg", "-v", "error", "-y", *inputs, "-/filter_complex", fpath, "-map", "[vout]", "-an", *RC.ENC_ARGS, "-pix_fmt", "yuv420p", "-t", str(total),
             *(["-progress", os.path.join(PDIR, TID + ".progress"), "-stats_period", "2"] if TID else []), video + ".part.mkv"])
        os.replace(video + ".part.mkv", video)
        ins_rec, opts, k2 = [], [], 0   # replay recipe: the same graph plus the finished mix as [aout]
        while k2 < len(inputs):
            if inputs[k2] == "-i": ins_rec.append(dict(path=inputs[k2 + 1], sha256=file_hash(inputs[k2 + 1]), options=opts)); opts = []; k2 += 2
            else: opts.append(inputs[k2]); k2 += 1
        ins_rec.append(dict(path=mix, sha256=file_hash(mix), options=[]))
        rpath = os.path.join(work, "filter_replay.txt")
        open(rpath, "w", encoding="utf-8").write(";\n".join(filt) + f";\n[{len(ins_rec) - 1}:a]anull[aout]")
        json.dump(dict(duration=round(total, 3), inputs=ins_rec, filter=dict(path=rpath, sha256=file_hash(rpath)), dependencies=[dict(path=ass_path, sha256=file_hash(ass_path))]),
                  open(os.path.join(work, "replay_recipe.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    else:
        comp_jobs = []
        for k, s in enumerate(segs):
            t_lo, t_hi = s["start"], s["start"] + s["dur"]
            z, c, e = in_range(t_lo, t_hi)
            maps_here = [(os.path.basename(mp), m0) for mp, m0, m1 in map_in if m1 > t_lo and m0 < t_hi]
            intro_here = intro_in if intro_in and intro_in[2] > t_lo and intro_in[1] < t_hi else None
            # the title layer is redrawn every run, so it enters the key by content, not by file time
            fp = RC.fingerprint(s["key"], round(t_lo, 3), s["dur"], ass_head, e, z, c, maps_here, intro_here and (intro_here[1], intro_here[2], file_hash(intro_here[0])), k == 0, k == len(segs) - 1, round(total, 3), RC.ENC_ARGS, W, H,
                                files=[s["file"]] + [mp for mp, m0, m1 in map_in if m1 > t_lo and m0 < t_hi])
            s["comp"] = os.path.join(work, f"comp_{k:03d}_{fp}.mkv")
            if not os.path.exists(s["comp"]): comp_jobs.append((k, s, z, c))
        def composite(job):
            k, s, z, c = job
            t_lo, t_hi = s["start"], s["start"] + s["dur"]
            inputs = ["-i", s["file"]]
            filt = video_graph(t_lo, t_hi, inputs, z, c, k == 0, k == len(segs) - 1)
            filt[0] = filt[0].replace("[0:v]", f"[0:v]setpts=PTS+{t_lo:.6f}/TB,", 1)   # absolute time in, ...
            # ... segment time out, rewritten onto an exact 1/FPS grid: the mkv's millisecond timestamps would otherwise jitter by a frame
            filt[-1] = filt[-1].replace("[vout]", f",setpts=PTS-STARTPTS,settb=1/{FPS},setpts=N[vout]").replace("null,setpts", "setpts")
            fpath = s["comp"] + ".filter.txt"
            open(fpath, "w", encoding="utf-8").write(";\n".join(filt))
            run(["ffmpeg", "-v", "error", "-y", "-reinit_filter", "0", *inputs, "-/filter_complex", fpath, "-map", "[vout]", "-an", "-frames:v", str(s["nf"]),
                 *RC.ENC_ARGS, "-pix_fmt", "yuv420p", s["comp"] + ".part.mkv"])
            os.replace(s["comp"] + ".part.mkv", s["comp"]); os.remove(fpath)
            return k
        keep = {os.path.basename(s["comp"]) for s in segs}
        for old in [f for f in os.listdir(work) if f.startswith("comp_") and f.endswith(".mkv") and f not in keep]:
            try: os.remove(os.path.join(work, old))   # composites of a previous version of this shot are dead weight
            except OSError: pass
        print(f"composite: {len(comp_jobs)} shots to render, {len(segs) - len(comp_jobs)} cached", flush=True)
        meta(completed_units=len(segs) - len(comp_jobs), total_units=len(segs), duration_seconds=round(total, 2))
        if comp_jobs:
            PAR = max(1, int(os.environ.get("VLOG_PAR", "3")))
            done_n = len(segs) - len(comp_jobs)
            with ThreadPoolExecutor(PAR) as ex:
                for _ in ex.map(composite, comp_jobs):
                    done_n += 1; meta(completed_units=done_n); BOARD.step("mix", done_n, len(segs))
        clst = os.path.join(work, "concat_comp.txt")
        with open(clst, "w", encoding="utf-8") as f:   # video-only mkv carries no last-frame duration: give the concat demuxer each piece's exact length
            for s in segs: f.write("file '" + s["comp"].replace("\\", "/") + "'\nduration " + f"{s['nf'] / FPS:.6f}" + "\n")
        video = os.path.join(work, f"video_{RC.fingerprint([os.path.basename(s['comp']) for s in segs])}.mkv")
        if not os.path.exists(video):
            for old in [f for f in os.listdir(work) if re.match(r"video(_full)?_[0-9a-f]{12}\.mkv$", f)]:
                try: os.remove(os.path.join(work, old))
                except OSError: pass
            run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", clst, "-c", "copy", video + ".part.mkv"]); os.replace(video + ".part.mkv", video)
        json.dump([dict(shot=k, file=os.path.basename(s["file"]), composite=os.path.basename(s["comp"]), start=round(s["start"], 3), dur=round(s["dur"], 3)) for k, s in enumerate(segs)],
                  open(os.path.join(work, "composite_manifest.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    stage("picture")
    # ---------- 8. mux: finished picture + finished mix -> out.mp4; the true-peak guard measures the encoded AAC ----------
    meta(completed_units=None, total_units=None, duration_seconds=round(total, 2), progress_file=(TID + ".progress") if TID else None)
    run(["ffmpeg", "-v", "error", "-y", "-i", video, "-i", mix, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
         "-movflags", "+faststart", "-t", str(total), *(["-progress", os.path.join(PDIR, TID + ".progress"), "-stats_period", "2"] if TID else []), out_path])
    import tp_fix   # true-peak guard measured on the encoded AAC (limit -1 dBTP); re-encodes the audio only when needed
    print("true peak", tp_fix.fix(out_path, out_path, -1.0), flush=True)
    meta(status="completed", completed_at=now())
    BOARD.ok()
    print("DONE", out_path, round(total, 1), "s", "faces:", sum(1 for s in segs if s["face"])); stage("mux + true peak")

    qa_flashes = []
    for flash in cuts:
        n = next(i for i, seg in enumerate(segs) if seg["start"] == flash)
        qa_flashes.append(dict(t=flash, from_place=_pl(segs[n-1]["ch"]), to_place=_pl(segs[n]["ch"])))
    source_durations = {s["fname"]: probe_dur(os.path.join(src_dir, s["fname"])) for s in segs if s["mode"] == "talk"}
    qa_exports.snapshot(qa_dir, edl, segs, qa_facts, sfx, qa_flashes, ass_path, source_durations)
    # everything export_jianying_draft.py needs to rebuild this cut as an editable 剪映 draft (hand-tweak export, not a renderer)
    json.dump(dict(name=os.path.splitext(os.path.basename(out_path))[0], out=out_path, W=W, H=H, fps=FPS, total=round(total, 3), ass=ass_path, mix=mix, music=music,
                   assets=ASSETS, vo=[(round(t0, 3), m, round(d, 3)) for t0, m, d in vo_items], sfx=[(round(t0, 3), f, g) for t0, f, g in sfx],
                   maps=[(mp, round(m0, 3), round(m1, 3)) for mp, m0, m1 in map_in], intro=intro_in and (intro_in[0], round(intro_in[1], 3), round(intro_in[2], 3)),
                   shots=[dict(source=s["plan"].get("src") or os.path.join(src_dir, s["fname"]), **{"in": s["in"]}, dur=round(s["dur"], 3), start=round(s["start"], 3), mode=s["mode"],
                               vol={"talk": 1.0, "mute": 0.0}.get(s["mode"], s["plan"].get("vol", 0.3))) for s in segs]),
              open(os.path.join(work, "draft_inputs.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    qa_exports.finish(qa_dir, out_path, __file__, dict({k: os.environ.get(k) for k in SWITCHES}, zoom_windows=len(zoom_wins), strips_shared_with_label=shared_strips,
                                                       trn05_plain_legs=plain_legs, cut_ok=cut_ok,
                                                       renderer_version=RC.VERSION, composite=MODE_C))
    print("QA evidence:", qa_dir, flush=True); stage("qa evidence")
