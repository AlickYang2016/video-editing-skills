# Verifies an episode's layout board (layout.json written by render_p.py): no two overlays share screen space at the
# same time, and nothing but speech captions sits inside a climax / interaction-hold / cold-open zone.
# usage: check_layout.py <workdir>/layout.json [more.json ...]   (exit code 1 on any conflict)
import sys, json
from layout_plan import hit
def count(items, zones, verbose=True, limit=40):
    n = 0
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if a["kind"] == "intro" or b["kind"] == "intro": continue
            if a["t0"] < b["t1"] - 0.05 and b["t0"] < a["t1"] - 0.05 and hit(a["rect"], b["rect"], 0):
                n += 1
                if verbose and n <= limit: print(f"  OVERLAP {a['kind']}[{a['t0']}-{a['t1']}] {a['label']}  x  {b['kind']}[{b['t0']}-{b['t1']}] {b['label']}")
        if a["kind"] not in ("sub", "intro", "chapter", "route", "ending") and any(z[0] < a["t1"] - 0.05 and a["t0"] < z[1] - 0.05 for z in zones):
            n += 1
            if verbose: print(f"  IN-ZONE {a['kind']}[{a['t0']}-{a['t1']}] {a['label']}")
    return n
if __name__ == "__main__":
    bad = 0
    for p in sys.argv[1:]:
        d = json.load(open(p, encoding="utf-8")); n = count(d["items"], d["zones"])
        print(p, "conflicts:", n, "items:", len(d["items"])); bad += n
    sys.exit(1 if bad else 0)
