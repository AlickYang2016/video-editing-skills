# Voice-based cut check (CUT-09): Silero VAD on each clip's ORIGINAL audio, independent of
# subtitles and ASR. For every segment that plays its sound (not "mute", not the montage): no speech across the in/out point,
# the out point >= 1.2 s after the last speech that ends before it, and no speech starting within 1.5 s after it.
# --fix extends talk shots to the next point that satisfies this (or the clip end) and mutes b-roll; prints what changed.
# A segment with "sound_moment": true (AUD-09: announcement, whistle, performance) is reported but never changed by --fix.
# The rows are a list to listen through, not a verdict (qa.md): voice activity cannot tell the creator's voice from harbour wind or a
# crowd, and the 1.2 s / 1.5 s windows are defaults. A cut inside a sentence is judged on words (check_speech.py) and by the
# renderer's CUT-03 check. Exit code 0; --strict exits 1 when any cut is listed (the old gate).
# usage: check_vad.py <edl.json> [--fix] [--json] [--strict]
import sys, os, json, subprocess, hashlib, numpy as np
if os.environ.get("VLOG_TOOLS"): sys.path.insert(0, os.environ["VLOG_TOOLS"])   # optional project tools folder (CUDA helper)
try: import cuda_dlls  # noqa: F401  (Windows GPU DLL setup; not needed on CPU)
except ImportError: pass
from faster_whisper.vad import get_speech_timestamps, VadOptions
P = sys.argv[1]; FIX = "--fix" in sys.argv
edl = json.load(open(P, encoding="utf-8"))
idx = {int(l.split(",", 1)[0]): l.strip().split(",", 1)[1] for l in open(edl["index_csv"], encoding="utf-8-sig") if l.split(",", 1)[0].strip().isdigit()}
CACHE = os.environ.get("VLOG_VAD_CACHE", "vad_cache"); os.makedirs(CACHE, exist_ok=True)
def speech(i):
    src = os.path.join(edl["source_dir"], idx[i]); stat = os.stat(src); key = os.path.join(CACHE, hashlib.sha256(f"{os.path.abspath(src)}:{stat.st_size}:{stat.st_mtime_ns}".encode()).hexdigest() + ".json")
    if os.path.exists(key): return json.load(open(key))
    pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", src], capture_output=True, text=True)
    if pr.returncode != 0: sys.exit(f"check_vad: cannot read {src}: {pr.stderr.strip()[:200]}")
    if not pr.stdout.strip():   # verified: the clip has no audio stream (AUD-10 pads it with silence)
        v = {"dur": 0, "sp": [], "no_audio": True}; json.dump(v, open(key, "w")); return v
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True)
    if r.returncode != 0 or not r.stdout: sys.exit(f"check_vad: audio decode failed for {src}: {r.stderr.decode(errors='replace').strip()[:200]}")
    au = np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768
    sp = [[x["start"] / 16000, x["end"] / 16000] for x in get_speech_timestamps(au, VadOptions(threshold=0.5, min_silence_duration_ms=250, speech_pad_ms=30))] if len(au) else []
    json.dump({"dur": len(au) / 16000, "sp": sp}, open(key, "w")); return {"dur": len(au) / 16000, "sp": sp}
def bad_out(sp, b):
    return [s for s in sp if (s[0] < b < s[1]) or (b - 1.19 < s[1] <= b) or (b <= s[0] < b + 1.5)]   # 1.19: float guard
n = 0
rows = []
checked = 0
# the renderer mutes only the highlight-montage chapter (render_p.py TC: chapter 1 when chapter 0 is a cold open, else 0);
# a cold open plays its talk and is checked like any other chapter
TC = 1 if edl["chapters"] and edl["chapters"][0].get("cold") else 0
for ci, c in enumerate(edl["chapters"]):
    if ci == TC: continue
    segs = c["segments"]
    for k, s in enumerate(segs):
        if s.get("mode") == "mute": continue
        checked += 1
        v = speech(s["i"]); sp = v["sp"]; a, b = s["in"], s["in"] + s["dur"]
        nx = segs[k + 1] if k + 1 < len(segs) else None
        cont = nx and nx["i"] == s["i"] and abs(nx["in"] - b) < 0.5
        ins = [x for x in sp if x[0] + 0.15 < a < x[1]]
        outs = [] if cont or b >= v["dur"] - 0.2 else bad_out(sp, b)
        rows.append(dict(chapter=ci, clip=s["i"], start=a, out=b, speech=sp, duration=v["dur"], no_audio=v.get("no_audio", False), clip_end=b >= v["dur"] - 0.2, status="voice_at_cut" if ins or outs else "ok", in_speech=ins, out_speech=outs))
        if not ins and not outs: continue
        n += 1; what = []
        if FIX and s.get("sound_moment"):
            what.append("kept: sound_moment (AUD-09), fix by hand")
        elif FIX and s.get("mode") != "talk":
            s["mode"] = "mute"; what.append("muted")
        elif FIX:
            if ins and a - ins[0][0] <= 3: s["in"] = round(max(0, ins[0][0] - 0.2), 2); s["dur"] = round(b - s["in"], 2); what.append(f"in->{s['in']}")
            nb = b
            while bad_out(sp, nb) and nb < v["dur"] - 0.2:
                nb = round(max(nb + 0.05, max(x[1] for x in bad_out(sp, nb)) + 1.2), 2)
            nb = min(nb, v["dur"]); 
            if nb != b: s["dur"] = round(nb - s["in"], 2); what.append(f"out {b:.1f}->{nb:.1f}")
        if "--json" not in sys.argv: print(f"ch{ci} {c.get('title','')} clip {s['i']} [{a:.1f}-{b:.1f}] {s.get('mode','b-roll')}: in-speech {len(ins)} out-speech {[(round(x[0],1),round(x[1],1)) for x in outs][:3]} {' '.join(what)}")
if "--json" in sys.argv: print(json.dumps(dict(checked=checked, failures=n, rows=rows), ensure_ascii=False))
else: print("VAD cut problems:", n)
if FIX:   # never overwrite the EDL without a copy of what it was
    import shutil, time; shutil.copyfile(P, P + ".bak_vadfix_" + time.strftime("%Y%m%d_%H%M%S"))
    json.dump(edl, open(P, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

if not FIX: sys.exit(1 if n and "--strict" in sys.argv else 0)
