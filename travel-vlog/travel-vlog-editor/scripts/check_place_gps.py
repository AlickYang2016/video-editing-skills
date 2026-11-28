"""PLACE-01: a place label only fires on a shot that was really filmed there (series-style.md).

usage: check_place_gps.py <edl.json> <index.csv> <coords.csv> <places.json> [--sight 300] [--hub 1000] [--json]

- edl.json: the renderer's EDL. A place is a per-shot "place" (preferred) or a chapter-level "place"
  (deprecated; the label is assumed to fire at chapter start + "place_delay").
- index.csv: rows "i,filename" (an optional header line is skipped).
- coords.csv: a header with at least File, Lat, Lon (the project's footage-to-episode table with coordinates (CSV)). File is the clip's
  path relative to the footage root (intake.md INT-03), so two cards' C0001.MP4 stay apart; a bare file name
  still works while it is unique. A shot whose name matches several rows is reported as 'ambiguous' (not checked).
- places.json: {"<place text>": {"lat": .., "lon": .., "kind": "sight"|"hub"}} or {"<place>": [lat, lon]};
  kind "hub" (station, port, airport) uses the larger radius. PLACE-04: when Google Timeline lags, a place may list
  "verified_shots" (clip paths as in coords.csv) with a "note" saying what in the picture proves the place
  (a sign, a landmark); a label on such a shot passes as 'picture_ok' whatever its GPS says. No note, no pass.

PLACE-05: by default the first label of a place sits on the first shot of the episode filmed there; when an earlier shot
already lies within the radius (or is picture-verified), the label is 'late' (in-place footage before the arrival).
Highlight teaser shots ("highlight": true, or a chapter with "highlights": true) are not counted.

Outcomes (qa.md): `too_far` (the shot's own GPS puts it away from the place) is broken: exit 1. `late` is a note
(the label is right but earlier footage was already there). `unmapped` (place not in places.json), `ambiguous` and
`no_gps` mean the data to check is missing: not checked, never a failure; the picture or what the creator says can still prove
the place (PLACE-04). The 300 m / 1 km radii are defaults. --strict exits 1 for too_far, late, ambiguous or unmapped
(the old gate).
"""
import argparse, csv, json, math, pathlib, sys


def haversine(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(d))


def read_index(path):
    out = {}
    for row in csv.reader(open(path, encoding='utf-8-sig')):
        if len(row) < 2:
            continue
        try:
            out[int(row[0])] = row[1].strip()
        except ValueError:
            continue  # header
    return out


def clip_key(name):
    return str(name).strip().replace('\\', '/').lstrip('./')


NO_GPS, AMBIGUOUS = 'no_gps', 'ambiguous'
BROKEN = ('too_far',)                          # GPS that exists contradicts the label
STRICT = ('unmapped', 'ambiguous', 'late')     # added by --strict


def read_coords(path):
    """{relative path: (lat, lon) | NO_GPS | AMBIGUOUS}; rows without coordinates keep their identity."""
    out = {}
    for row in csv.DictReader(open(path, encoding='utf-8-sig')):
        if not (row.get('File') or '').strip():
            continue
        key = clip_key(row['File'])
        try:
            val = (float(row['Lat']), float(row['Lon']))
        except (KeyError, TypeError, ValueError):
            val = NO_GPS
        out[key] = val if out.get(key, val) == val else AMBIGUOUS  # same path listed twice, differently
    return out


def lookup(coords, fname):
    """Coordinates for a shot's file: exact relative path first, else a unique base-name match."""
    key = clip_key(fname)
    if key in coords:
        hit = coords[key]
    else:
        base = pathlib.PurePosixPath(key).name
        hits = [v for k, v in coords.items() if pathlib.PurePosixPath(k).name == base]
        if not hits:
            return NO_GPS, None
        hit = hits[0] if len(hits) == 1 else AMBIGUOUS
    if hit in (NO_GPS, AMBIGUOUS) or hit is None:
        return (hit or AMBIGUOUS), None
    return 'ok', hit


def read_places(path):
    raw = json.loads(pathlib.Path(path).read_text(encoding='utf-8-sig'))
    out = {}
    for name, v in raw.items():
        if isinstance(v, (list, tuple)):
            out[name] = dict(lat=float(v[0]), lon=float(v[1]), kind='sight', verified=set())
        else:
            out[name] = dict(lat=float(v['lat']), lon=float(v['lon']), kind=v.get('kind', 'sight'),
                             verified={clip_key(f) for f in v.get('verified_shots', [])} if v.get('note') else set())
    return out


def all_shots(edl):
    return [s for ch in edl.get('chapters', []) for s in ch.get('segments', []) if 'i' in s or 'file' in s]


def is_highlight(edl, shot):
    """Teaser shots (PLACE-05 allows in-place footage there): "highlight": true, or a chapter with "highlights": true."""
    return bool(shot.get('highlight')) or any(ch.get('highlights') and any(s is shot for s in ch.get('segments', []))
                                              for ch in edl.get('chapters', []))


def at_place(shot, index, coords, place, sight, hub):
    """(True|False|None, distance): within the radius, picture-verified, or unknown without GPS."""
    fname = shot.get('file') or index.get(shot.get('i'))
    if fname and clip_key(fname) in place.get('verified', ()):
        return True, None
    found, ll = lookup(coords, fname) if fname else (NO_GPS, None)
    if found != 'ok':
        return None, None
    dist = haversine(ll[0], ll[1], place['lat'], place['lon'])
    return dist <= (hub if place['kind'] == 'hub' else sight), dist


def label_shots(edl):
    """Yield (place, shot, origin) for every place label the EDL will draw."""
    for c, ch in enumerate(edl.get('chapters', [])):
        segs = [s for s in ch.get('segments', []) if 'i' in s or 'file' in s]
        if ch.get('place') and segs:
            t, delay, shot = 0.0, float(ch.get('place_delay', 0) or 0), segs[0]
            for s in segs:  # the label fires at chapter start + place_delay: find that shot
                d = float(s.get('dur', 0) or 0)
                if t + d > delay:
                    shot = s
                    break
                t += d
            yield ch['place'], shot, f'chapter {c} (chapter-level place, deprecated)'
        for n, s in enumerate(segs):
            if s.get('place'):
                yield s['place'], s, f'chapter {c} shot {n}'


def check(edl, index, coords, places, sight=300.0, hub=1000.0):
    rows, seen, order = [], set(), all_shots(edl)
    for place, shot, origin in label_shots(edl):
        fname = shot.get('file') or index.get(shot.get('i'))
        row = dict(place=place, origin=origin, shot=shot.get('i', shot.get('file')), file=fname)
        found, ll = lookup(coords, fname) if fname else ('no_gps', None)
        if place not in places:
            row['status'] = 'unmapped'
        elif found != 'ok':
            row['status'] = found
        else:
            p = places[place]
            dist = haversine(ll[0], ll[1], p['lat'], p['lon'])
            limit = hub if p['kind'] == 'hub' else sight
            row.update(distance_m=round(dist), limit_m=limit, status='ok' if dist <= limit else 'too_far')
        if place in places and fname and clip_key(fname) in places[place].get('verified', ()) and row['status'] in ('too_far', NO_GPS):
            row['status'] = 'picture_ok'
        if place in places and place not in seen and row['status'] in ('ok', 'picture_ok'):
            for earlier in order[:next((k for k, s in enumerate(order) if s is shot), 0)]:
                if not is_highlight(edl, earlier) and at_place(earlier, index, coords, places[place], sight, hub)[0]:
                    row.update(status='late', first_shot=earlier.get('i', earlier.get('file')))
                    break
        seen.add(place)
        rows.append(row)
    return rows


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('edl'); p.add_argument('index'); p.add_argument('coords'); p.add_argument('places')
    p.add_argument('--sight', type=float, default=300.0, help='metres allowed for sights, shops, shrines')
    p.add_argument('--hub', type=float, default=1000.0, help='metres allowed for stations, ports, airports')
    p.add_argument('--json', action='store_true')
    p.add_argument('--strict', action='store_true', help='exit 1 for too_far, late, ambiguous or unmapped (the old gate)')
    a = p.parse_args(argv)
    edl = json.loads(pathlib.Path(a.edl).read_text(encoding='utf-8-sig'))
    rows = check(edl, read_index(a.index), read_coords(a.coords), read_places(a.places), a.sight, a.hub)
    bad = [r for r in rows if r['status'] in (BROKEN + STRICT if a.strict else BROKEN)]
    if a.json:
        print(json.dumps(dict(labels=rows, failures=len(bad)), ensure_ascii=False, indent=1))
    else:
        for r in rows:
            extra = f" {r['distance_m']} m (limit {r['limit_m']:.0f})" if 'distance_m' in r else ''
            extra += f" (filmed there from shot {r['first_shot']})" if 'first_shot' in r else ''
            print(f"{r['status']:8} {r['place']} <- shot {r['shot']} {r['file'] or ''}{extra}  [{r['origin']}]")
        print(f'{len(rows)} labels, {len(bad)} broken' + (' (strict)' if a.strict else ''))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
