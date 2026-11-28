"""SEL-01 / SEL-02: no source window is used twice (footage-catalog.md).

usage: check_reuse.py <edl.json | plan.json> [--overlap 0.5] [--json]

Accepts the skill's plan (a list of shots or {"shots": [...]} with source/start/end) and the
project renderer's EDL ({"chapters": [{"segments": [{"i"|"file", "in", "dur"}]}]}). A shot marked
"reuse": true is an intentional callback and is skipped. An unmarked overlap is a note (qa.md): the creator minds the same
picture twice inside the opening minute; a shot from the opening that comes back later is fine. Exit code 0; --strict exits 1 when an unmarked overlap exists (the old gate).
"""
import argparse, json, pathlib, sys


def shots(data):
    if isinstance(data, dict) and 'chapters' in data:
        out = []
        for c, ch in enumerate(data['chapters']):
            for s in ch.get('segments', []):
                if s.get('image'):
                    continue
                key = s.get('file', s.get('i'))
                if key is None or 'in' not in s or 'dur' not in s:
                    continue
                out.append(dict(source=str(key), start=float(s['in']), end=float(s['in']) + float(s['dur']),
                                reuse=bool(s.get('reuse')), where=f"chapter {c} {ch.get('title') or ''}".strip()))
        return out
    if isinstance(data, dict):
        data = data.get('shots')
    if not isinstance(data, list):
        raise ValueError('expected a plan list, {"shots": [...]} or {"chapters": [...]}')
    return [dict(source=str(s['source']), start=float(s['start']), end=float(s['end']), reuse=bool(s.get('reuse')),
                 where=f'shot {n}') for n, s in enumerate(data)]


def overlaps(items, min_overlap=0.5):
    found = []
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            x, y = items[a], items[b]
            if x['source'] != y['source'] or x['reuse'] or y['reuse']:
                continue
            ov = min(x['end'], y['end']) - max(x['start'], y['start'])
            if ov > min_overlap:
                found.append(dict(source=x['source'], overlap=round(ov, 2), first=x['where'], second=y['where'],
                                  a=[x['start'], x['end']], b=[y['start'], y['end']]))
    return found


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('plan', type=pathlib.Path)
    p.add_argument('--overlap', type=float, default=0.5, help='seconds of overlap that count as reuse')
    p.add_argument('--json', action='store_true')
    p.add_argument('--strict', action='store_true', help='exit 1 on any unmarked reuse (the old gate)')
    a = p.parse_args(argv)
    items = shots(json.loads(a.plan.read_text(encoding='utf-8-sig')))
    found = overlaps(items, a.overlap)
    report = dict(shots=len(items), distinct_sources=len({s['source'] for s in items}), reuse=found)
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f"{report['shots']} shots from {report['distinct_sources']} sources; {len(found)} unmarked reuse")
        for f in found:
            print(f"  {f['source']}: {f['a']} ({f['first']}) vs {f['b']} ({f['second']}) overlap {f['overlap']} s")
    return 1 if (a.strict and found) else 0


if __name__ == '__main__':
    sys.exit(main())
