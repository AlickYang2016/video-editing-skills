# Series continuity plan (creator-approved; data from the project's 系列总表.csv): for every episode its series + EP label,
# the "上集：地点" line, the ending (question -> next-episode teaser with 2.5 s of the next episode's own footage -> channel
# signature) and the finale / single-episode variants. Writes work/series_plan.json, read by render_p.py.
# usage: python build_series_plan.py
import os, csv, json
from renderer_config import PROJECT as R, load_json, registry_rows
W = os.path.join(R, "work")
EDL = load_json("edl_paths.json", {})
SIGN = os.environ.get("VLOG_SIGNATURE", "")
rows = registry_rows()
Q = load_json("questions.json", {})

def first_shot(code):
    """2.5 s of the next episode's title shot (its first montage clip), as an absolute source path + in point."""
    e = json.load(open(os.path.join(W, EDL[code]), encoding="utf-8"))
    s = e["chapters"][0]["segments"][0]
    idx = {int(l.split(",", 1)[0]): l.strip().split(",", 1)[1] for l in open(e["index_csv"], encoding="utf-8-sig") if l.strip()}   # paths may contain commas
    p = s.get("src") or idx[s["i"]]
    if not os.path.isabs(p): p = os.path.join(e["source_dir"], p)
    return {"src": p, "i": s["i"], "in": round(s["in"] + 0.4, 2), "dur": 2.5}

if __name__ == "__main__":
    plan = {}
    for k, r in enumerate(rows):
        code = r["内部代码"]
        if code in ("", "—") or code not in EDL: continue
        series, ep, place = r["系列"], r["EP"], r["地点"]
        label = f"{series} {ep}".strip()
        prev = next((p for p in reversed(rows[:k]) if p["系列"] == series and p["EP"] and p["地点"]), None) if ep and ep != "EP01" else None
        nxt = next((n for n in rows[k + 1:] if n["系列"] == series and n["内部代码"] not in ("", "—")), None)
        tail = r["片尾预告文字"]
        end = {"question": Q.get(code, ""), "signature": SIGN}
        if tail.startswith("下集预告") and nxt and nxt["内部代码"] in EDL:
            end["teaser"] = [tail]; end["teaser_clip"] = first_shot(nxt["内部代码"])
        elif "全" in tail and "完" in tail:
            end["teaser"] = [tail.split("｜")[0], tail.split("｜")[1] if "｜" in tail else "下个系列见"]; end["final"] = True
        plan[os.path.basename(EDL[code])[:-5]] = {"code": code, "series": series, "ep": ep, "label": label, "place": place,
                                                  "prev": f"上集：{prev['地点']}" if prev else "", "ending": end}
    json.dump(plan, open(os.path.join(W, "series_plan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(len(plan), "episodes")
    for k2, v in list(plan.items())[:4]: print(k2, v)
