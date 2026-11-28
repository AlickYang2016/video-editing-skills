# Series continuity for render_p.py (data from work/series_plan.json; rule text in series-style.md "Ending"):
#  - title card: series + EP label in the small line, plus a "上集：地点" line for EP02 on
#  - ending: a question to viewers -> "下集预告｜系列 EPxx · 地点" over TEASE s (8-12 s, default 10) of the next episode's own
#            footage -> the channel signature on the last shot. Finales say "系列 · 全 N 集完 / 下个系列见"; single episodes only ask + sign.
import os, json, hashlib
from pathlib import Path
from renderer_config import PROJECT
STYLES = ["Style: Ending,Microsoft YaHei,72,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,1,0,0,0,100,100,3,0,1,5,3,5,60,60,0,1",
          "Style: Sign,Microsoft YaHei,52,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,8,0,1,0,3,5,60,60,0,1"]
TEASE_MIN, TEASE_MAX, TEASE_DEFAULT, SIGN = 8.0, 12.0, 10.0, 3.0
TEASE = TEASE_DEFAULT   # set per episode by apply_plan() from teaser_clip.dur, clamped to the rule's 8-12 s

def _teaser_len(tc):
    want = float(tc.get("dur", TEASE_DEFAULT))
    if not TEASE_MIN <= want <= TEASE_MAX:
        print(f"  ENDING teaser {want:g} s is outside 8-12 s (series-style.md): using {min(max(want, TEASE_MIN), TEASE_MAX):g} s", flush=True)
        want = min(max(want, TEASE_MIN), TEASE_MAX)
    return want

def apply_plan(edl, edl_path):
    if os.environ.get("NO_SERIES"): return None
    configured = os.environ.get('VLOG_SERIES_PLAN')
    parent = Path(edl_path).resolve().parent
    candidates = [Path(configured)] if configured else [Path(PROJECT) / 'work' / 'series_plan.json', parent / 'series_plan.json', parent.parent / 'series_plan.json']
    p = next((p for p in candidates if p.is_file()), None)
    if p is None: return None
    pe = json.load(open(p, encoding="utf-8")).get(os.path.splitext(os.path.basename(edl_path))[0])
    if not pe: return None
    if edl.get("intro"):
        coords = edl["intro"]["small"].split("·")[0].strip()
        edl["intro"]["small"] = f"{coords}  ·  {pe['label']}"
        edl["intro"]["prev"] = pe.get("prev", "")
    if edl.get("episode_title"):
        edl["episode_title"]["sub"] = f"{pe['label']} · {pe['place']}" if pe.get("place") and pe.get("ep") else pe["label"] + (" · " + pe["place"] if pe.get("place") else "")
    edl["ending"] = pe["ending"]; edl.pop("end_card", None)
    # ending pictures: the next episode's own footage under the teaser, then this episode's title shot for the signature
    last = edl["chapters"][-1]["segments"]; first = edl["chapters"][0]["segments"][0]
    tc = pe["ending"].get("teaser_clip")
    global TEASE
    if tc:
        TEASE = _teaser_len(tc)
        last.append({"i": tc["i"], "in": tc["in"], "dur": TEASE, "mode": "mute", "src": tc["src"], "beauty": False, "stab": False, "ending": "teaser"})
    sig = {"i": first["i"], "in": round(first["in"] + 1.0, 2), "dur": SIGN, "mode": "mute", "beauty": False, "stab": False, "ending": "sign"}
    if first.get("src"): sig["src"] = first["src"]
    last.append(sig)
    return pe

def src_key(s):
    return ("_x" + hashlib.md5(s["src"].encode()).hexdigest()[:6]) if s.get("src") and s.get("ending") == "teaser" else ""

def ass_lines(edl, total, ts, cx, cy):
    """Dialogues for the ending. The last SIGN s are the signature shot; with a teaser clip the TEASE s before it are the next episode."""
    e = edl.get("ending") or {}; out = []
    q, tz, sig = e.get("question"), e.get("teaser") or [], e.get("signature")
    has_clip = bool(e.get("teaser_clip"))
    t_sig = total - SIGN; t_tz = t_sig - TEASE if has_clip else total - 6.0
    if q:
        q1 = (t_tz if has_clip else total - 6.3)
        out.append(f"Dialogue: 6,{ts(q1 - 5.2)},{ts(q1 - 0.2)},Ending,,0,0,0,,{{\\fad(400,300)\\an5\\pos({cx},{cy - 40})}}{q}")
    if tz:
        a1 = t_sig if has_clip else total
        out.append(f"Dialogue: 6,{ts(t_tz)},{ts(a1)},Chapter,,0,0,0,,{{\\fad(300,250)\\pos({cx},{cy - 60})}}{tz[0]}")
        if len(tz) > 1: out.append(f"Dialogue: 6,{ts(t_tz + 0.4)},{ts(a1)},ChapterSub,,0,0,0,,{{\\fad(300,250)\\pos({cx},{cy + 50})}}{tz[1]}")
    if sig:
        s0 = t_sig if has_clip or not tz else total - 3.5
        y = cy if has_clip or not tz else cy + 200
        out.append(f"Dialogue: 6,{ts(s0 + 0.2)},{ts(total)},Sign,,0,0,0,,{{\\fad(500,0)\\an5\\pos({cx},{y})}}{sig}")
    return out
