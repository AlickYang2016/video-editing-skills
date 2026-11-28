# Route-map sanity check (a land leg was once drawn straight across a bay).
# For every map leg in the given EDLs, sample the drawn polyline (endpoints + route_map.via waypoints) and report legs
# whose land transport (train, car, bus, walk) runs over water. Ferries and flights may cross water.
# usage: check_routes.py <edl.json> [...]
import sys, os, json, glob
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "project_renderer"))   # route_map lives with the renderer
import route_map   # project helper: LL (station coordinates), via(a, b) waypoints, land() polygons

def inside(pt, ring):
    x, y = pt; c = False; n = len(ring)
    for i in range(n):
        x1, y1 = ring[i][:2]; x2, y2 = ring[(i + 1) % n][:2]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1: c = not c
    return c

def on_land(lat, lon):
    for (a, b, c, d), ring in route_map.land():
        if a <= lon <= c and b <= lat <= d and inside((lon, lat), ring): return True
    return False

def legs(edl):
    m = edl.get("map") or {}
    r, modes = m.get("route") or [], m.get("modes") or []
    for k in range(1, len(r)):
        yield r[k - 1], r[k], modes[k - 1] if k - 1 < len(modes) else "local"

def check(path, n=60):
    edl = json.load(open(path, encoding="utf-8")); bad = []
    for a, b, mode in legs(edl):
        if mode in ("ferry", "flight") or a not in route_map.LL or b not in route_map.LL: continue
        pts = [route_map.LL[a]] + [tuple(p) for p in route_map.via(a, b)] + [route_map.LL[b]]
        samp = []
        for (la1, lo1), (la2, lo2) in zip(pts, pts[1:]):
            samp += [(la1 + (la2 - la1) * t / n, lo1 + (lo2 - lo1) * t / n) for t in range(n)]
        wet = sum(1 for la, lo in samp if not on_land(la, lo)) / len(samp)
        if wet > 0.12: bad.append((a, b, mode, round(wet * 100)))
    return bad

def straight(path, far=40):
    """Land legs between two stops at least `far` km apart that have no waypoints, so the map draws one ruler-straight line
    (a long high-speed rail leg once came out as a straight chord in a published film; INFO-05 says a
    route follows the real line). 40 km is a default: about where a straight line on the inset stops looking like a track.
    A note, not a failure: a line that really is straight stays, and is mentioned in the delivery note."""
    import math
    edl = json.load(open(path, encoding="utf-8")); out = []
    for a, b, mode in legs(edl):
        if mode in ("ferry", "flight", "plane", "jet", "walk") or a not in route_map.LL or b not in route_map.LL or route_map.via(a, b): continue
        (la1, lo1), (la2, lo2) = route_map.LL[a], route_map.LL[b]
        km = math.hypot((la1 - la2) * 111.0, (lo1 - lo2) * 111.0 * math.cos(math.radians((la1 + la2) / 2)))
        if km >= far: out.append((a, b, mode, round(km)))
    return out

if __name__ == "__main__":
    files = [f for x in sys.argv[1:] for f in glob.glob(x)]
    total = 0
    for f in files:
        for a, b, mode, w in check(f):
            total += 1; print(f"{os.path.basename(f)}: {a} -> {b} ({mode}) {w}% of the drawn line is over water")
        for a, b, mode, km in straight(f):
            print(f"{os.path.basename(f)}: note: {a} -> {b} ({mode}) {km} km with no waypoints, drawn as one straight line")
    print("legs over water:", total)
