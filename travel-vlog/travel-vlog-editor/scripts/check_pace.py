"""TRN-03 / TRN-05 / SCN-02 / SCN-03 / INFO-02 / INFO-08 / STORY-03 and the overlay counts of series-style.md.

usage: check_pace.py <timeline.json | plan.json | edl.json> [--captions work/<version>/captions.json
                     [--captions-source-relative]] [--facts facts.json] [--budget 4] [--budget-moving 10]
                     [--window 30] [--run 30] [--immersive-max 60] [--immersive-limit 2]
                     [--card-gap 0] [--card-max 0] [--line-max 3]
                     [--promise-share 0.2] [--promise-after 0.5] [--json]

timeline.json is what `vlog.py compile` writes (shots with `timeline`, `duration` and the plan's keys);
a plan (list or {"shots": [...]}) is laid out end to end instead; the renderer's EDL
({"chapters": [{"segments": [...]}]}) is laid out by each segment's `dur` (image segments included),
`scene` taken from the segment or its chapter. Captions are read in timeline seconds (the compiled
work/<version>/captions.json); pass --captions-source-relative for the project-root captions.json.
facts.json is always source-relative (project file) and is mapped through the shots; an entry with
`"kind": "line"` is a one-line text (INFO-08), everything else is a card.

Findings:
  transition_check_empty  fewer than two distinct `scene` values: the transition check could not run
  transition_over_budget  from the last meaningful moment of a scene to the first meaningful moment of
                          the next (scene = change of the shot's `scene`), more than the budget: --budget
                          seconds, or --budget-moving when every transit shot in between is a `passage`
                          with `moving: true` (first-person footage with live sound); passage/establish
                          shots without `content_reason` count as transition; the finding names its budget
  empty_window            a --window-second window with no new shot, no caption, no card and no label
                          (windows inside a climax or hold shot are exempt)
  nobody_run              more than --run seconds of timeline not covered by a talk shot, a `person: true` shot
                          or a caption (only the caption's own seconds count, not the whole shot it lies on;
                          climax / hold / immersive shots break a run and are not counted)
  immersive_over_60s      one declared immersive passage longer than --immersive-max
  immersive_too_many      more than --immersive-limit (default 2, an assistant-set number) immersive passages
  card_spacing            two cards on screen together or less than 1 s apart (or closer than --card-gap, if set)
  card_too_long           a card longer than --card-max seconds (off by default: INFO-02 does not cap cards)
  line_too_long           a one-line text (`kind: line`) on screen longer than --line-max seconds (INFO-08)
  route_mode_missing      an EDL with a `route` whose `route_modes` does not name a transport for every leg (TRN-05: the
                          renderer draws such a leg as a plain line without a vehicle icon and prints NOTE TRN-05)
  route_mode_unknown      a `route_modes` entry that is not plane / train / ferry / bus / car / walk
  promise_short           the longest continuous run of `promise: true` shots is shorter than --promise-share of the runtime (STORY-03)
  promise_early           that run starts before --promise-after of the runtime (not reported when every shot is marked:
                          a single-subject episode is the promise from start to end, STORY-03)
  promise_unmarked        no shot carries `promise: true`: the STORY-03 comparison did not run (not checked, not a failure)
The report also carries the counts `strips` and `chapter_titles` (series-style.md: every appearance needs a
reason in the delivery note; there is no cap, so they are counts, not findings): in an EDL a strip is a chapter
with `stop` and `title` under a `route` (travel chapters only when any chapter is `travel`) and a centre title
is a `title` on a non-travel chapter; in a plan/timeline, shots with `strip: true` / `chapter_title: true`.
Every finding is a note for the editor to read and judge (qa.md): pace, transition lengths, card timing, counts and
missing tags never fail anything, and the numbers are defaults to compare with, not pass marks. Exit code 0;
--strict exits 1 on any finding (the old gate).
"""
import argparse, json, pathlib, sys

TRANSIT = ('passage', 'establish')
MODES = ('plane', 'train', 'ferry', 'bus', 'car', 'walk', 'jet', 'red_train', 'local', 'flight')


def route_modes(data):
    """TRN-05: legs of an EDL `route` whose transport is missing or unknown (the renderer draws them as plain lines)."""
    if not (isinstance(data, dict) and data.get('route')):
        return []
    legs = len(data['route']) - 1
    modes = data.get('route_modes') or []
    found = []
    if len(modes) < legs:
        found.append(dict(kind='route_mode_missing', legs=legs, given=len(modes)))
    found += [dict(kind='route_mode_unknown', leg=i + 1, mode=m) for i, m in enumerate(modes) if m not in MODES]
    return found


def overlay_counts(data):
    """How many progress strips and centre chapter titles the EDL (or plan) would show."""
    if isinstance(data, dict) and 'chapters' in data:
        chapters = data['chapters']
        travel_scheme = any(c.get('travel') for c in chapters)
        strips = sum(1 for c in chapters if data.get('route') and c.get('stop') is not None and c.get('title')
                     and not c.get('climax') and (not travel_scheme or c.get('travel')))
        titles = sum(1 for c in chapters if c.get('title') and not (travel_scheme and c.get('travel')))
        return dict(strips=strips, titles=titles)
    shots = data.get('shots') if isinstance(data, dict) else data
    shots = shots if isinstance(shots, list) else []
    return dict(strips=sum(1 for s in shots if s.get('strip')), titles=sum(1 for s in shots if s.get('chapter_title')))


def layout(data):
    if isinstance(data, dict) and 'chapters' in data:
        rows = []
        for c, ch in enumerate(data['chapters']):
            for s in ch.get('segments', []):
                d = dict(s)
                d['duration'] = float(s.get('dur', 0))
                d.setdefault('scene', ch.get('scene', ch.get('title', f'chapter {c}')))
                if 'in' in s:
                    d['source'] = str(s.get('file', s.get('i')))
                    d['start'], d['end'] = float(s['in']), float(s['in']) + d['duration']
                d['where'] = f'chapter {c} segment {len(rows)}'
                rows.append(d)
        data = rows
    if isinstance(data, dict):
        data = data.get('shots')
    if not isinstance(data, list):
        raise ValueError('expected timeline.json, a plan list, {"shots": [...]} or {"chapters": [...]}')
    out, pos = [], 0.0
    for n, s in enumerate(data):
        d = dict(s)
        if 'timeline' not in d or 'duration' not in d:
            d['duration'] = float(s['end']) - float(s['start']) if 'duration' not in d else d['duration']
            d['timeline'] = pos
        d['timeline'], d['duration'] = float(d['timeline']), float(d['duration'])
        d['t_end'] = d['timeline'] + d['duration']
        d.setdefault('where', f'shot {n}')
        d['_talk'] = d.get('mode') == 'talk' or d.get('purpose') == 'talk'
        pos = d['t_end']
        out.append(d)
    return out


def to_timeline(items, shots):
    """Map source-relative cues ({source, start, end}) onto the timeline through the shots."""
    out = []
    for c in items:
        if "timeline_start" in c and "timeline_end" in c:
            out.append(dict(c, start=float(c["timeline_start"]), end=float(c["timeline_end"])))
            continue
        for s in shots:
            if s.get('source') != c.get('source'):
                continue
            a, b = max(float(s['start']), float(c['start'])), min(float(s['end']), float(c['end']))
            if b > a:
                out.append(dict(c, start=s['timeline'] + a - float(s['start']), end=s['timeline'] + b - float(s['start'])))
    return sorted(out, key=lambda c: c['start'])


def is_transit(s):
    return s.get('purpose') in TRANSIT and not s['_talk'] and not s.get('content_reason')


def content_end(scene_shots, captions):
    for s in reversed(scene_shots):
        if is_transit(s):
            continue
        if s['_talk'] and captions:
            inside = [c['end'] for c in captions if s['timeline'] <= c['end'] <= s['t_end']]
            if inside:
                return max(inside), s
        return s['t_end'], s
    return scene_shots[0]['timeline'], None


def content_start(scene_shots, captions):
    for s in scene_shots:
        if is_transit(s):
            continue
        if s['_talk'] and captions:
            inside = [c['start'] for c in captions if s['timeline'] <= c['start'] <= s['t_end']]
            if inside:
                return min(inside), s
        return s['timeline'], s
    return scene_shots[-1]['t_end'], None


def scenes(shots):
    groups, cur, key = [], [], object()
    for s in shots:
        k = s.get('scene')
        if cur and k != key:
            groups.append(cur)
            cur = []
        cur.append(s)
        key = k
    if cur:
        groups.append(cur)
    return groups


def _transit_shots(a, b, last, first):
    """The transit shots between the last content shot of scene A and the first content shot of scene B."""
    trailing = a[a.index(last) + 1:] if last in a else list(a)
    leading = b[:b.index(first)] if first in b else list(b)
    return [s for s in trailing + leading if is_transit(s)]


def transitions(shots, captions, budget, budget_moving=None):
    found = []
    groups = scenes(shots)
    if len({s.get('scene') for s in shots}) < 2:
        return [dict(kind='transition_check_empty', scenes=len({s.get('scene') for s in shots}))]
    for a, b in zip(groups, groups[1:]):
        t0, last = content_end(a, captions)
        t1, first = content_start(b, captions)
        gap = t1 - t0
        transit = _transit_shots(a, b, last, first)
        moving = bool(transit) and all(s.get('purpose') == 'passage' and s.get('moving') for s in transit)
        allowed = budget_moving if (moving and budget_moving is not None) else budget
        if gap > allowed:
            found.append(dict(kind='transition_over_budget', from_scene=a[0].get('scene'), to_scene=b[0].get('scene'),
                              t_start=round(t0, 2), t_end=round(t1, 2), gap=round(gap, 2), budget=allowed,
                              moving=moving, last_content=last['where'] if last else None,
                              first_content=first['where'] if first else None))
    return found


def _exempt(s):
    return s.get('purpose') in ('climax', 'hold')


def _merge(intervals):
    out = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def immersive_runs(shots):
    """Consecutive `immersive: true` shots (climax / hold excluded) as runs."""
    runs, start, where, prev_end = [], None, None, None
    for s in shots + [None]:
        imm = bool(s and s.get('immersive') and not _exempt(s))
        if imm and start is None:
            start, where = s['timeline'], s['where']
        if not imm and start is not None:
            runs.append(dict(t_start=round(start, 2), t_end=round(prev_end, 2), seconds=round(prev_end - start, 2), first=where))
            start = None
        if s:
            prev_end = s['t_end']
    return runs


def nobody_runs(shots, run_max=30.0, captions=(), immersive_max=60.0, immersive_limit=2):
    """SCN-03. Time counts as 'person' only while a talk shot, a `person: true` shot or a caption is on;
    a caption covers its own seconds, not the whole shot it lies on. Climax, hold and immersive shots break a
    run and are never counted as nobody. Immersive passages have their own limits."""
    captions = list(captions)
    found = []
    runs = immersive_runs(shots)
    for r in runs:
        if r['seconds'] > immersive_max:
            found.append(dict(kind='immersive_over_60s', **r))
    if len(runs) > immersive_limit:
        found.append(dict(kind='immersive_too_many', count=len(runs), limit=immersive_limit, starts=[r['t_start'] for r in runs]))
    if not shots:
        return found
    covered = [(s['timeline'], s['t_end']) for s in shots if s['_talk'] or s.get('person') or s.get('immersive') or _exempt(s)]
    covered += [(float(c['start']), float(c['end'])) for c in captions]
    total = shots[-1]['t_end']
    t, gaps = 0.0, []
    for a, b in _merge(covered):
        if a > t:
            gaps.append((t, min(a, total)))
        t = max(t, b)
    if t < total:
        gaps.append((t, total))
    for a, b in gaps:
        if b - a > run_max:
            first = next((s['where'] for s in shots if s['t_end'] > a), None)
            found.append(dict(kind='nobody_run', t_start=round(a, 2), t_end=round(b, 2), seconds=round(b - a, 2), first=first))
    return found


mode_runs = nobody_runs  # the old name


def empty_windows(shots, captions, facts, window):
    found = []
    total = shots[-1]['t_end']
    t = 0.0
    while t < total:
        u = min(t + window, total)
        if u - t < window / 2:
            break
        inside = [s for s in shots if s['timeline'] < u and s['t_end'] > t]
        if any(s.get('purpose') in ('climax', 'hold') and s['timeline'] <= t and s['t_end'] >= u for s in inside):
            t += window
            continue
        new_shot = any(t <= s['timeline'] < u for s in shots)
        label = any(s.get('place') and t <= s['timeline'] < u for s in shots)
        speech = any(c['start'] < u and c['end'] > t for c in captions)
        card = any(f['start'] < u and f['end'] > t for f in facts)
        if not (new_shot or label or speech or card):
            found.append(dict(kind='empty_window', t_start=round(t, 2), t_end=round(u, 2)))
        t += window
    return found


def card_spacing(facts, gap):
    found = []
    for a, b in zip(facts, facts[1:]):
        if b['start'] - a['start'] < gap or b['start'] - a['end'] < 1.0:
            found.append(dict(kind='card_spacing', first=round(a['start'], 2), second=round(b['start'], 2),
                              apart=round(b['start'] - a['start'], 2), back_to_back=b['start'] - a['end'] < 1.0))
    return found


def card_lengths(facts, card_max):
    if not card_max:
        return []   # INFO-02: no length cap unless one is asked for
    return [dict(kind='card_too_long', start=round(f['start'], 2), seconds=round(f['end'] - f['start'], 2), limit=card_max)
            for f in facts if f['end'] - f['start'] > card_max]


def is_line(f):
    return f.get('kind') == 'line'


def line_lengths(facts, line_max):
    return [dict(kind='line_too_long', start=round(f['start'], 2), seconds=round(f['end'] - f['start'], 2), limit=line_max)
            for f in facts if is_line(f) and f['end'] - f['start'] > line_max]


def promise(shots, share_min=0.2, after=0.5):
    """STORY-03: the longest continuous run of `promise: true` shots covers >= share_min of the runtime and starts after
    `after`. Returns (findings, marked); with no marked shot the finding is promise_unmarked (the comparison did not run).
    Every shot marked = a single-subject episode whose whole runtime is the promise: exempt (STORY-03)."""
    if not shots:
        return [], False
    if not any(s.get('promise') for s in shots):
        return [dict(kind='promise_unmarked')], False
    if all(s.get('promise') for s in shots):
        return [], True
    total = shots[-1]['t_end']
    runs, cur = [], None
    for s in shots:
        if s.get('promise'):
            if cur and abs(cur[1] - s['timeline']) < 0.05:
                cur[1] = s['t_end']
            else:
                cur = [s['timeline'], s['t_end']]; runs.append(cur)
        else:
            cur = None
    start, end = max(runs, key=lambda r: r[1] - r[0])
    seconds = end - start
    found = []
    if seconds / total < share_min:
        found.append(dict(kind='promise_short', seconds=round(seconds, 2), share=round(seconds / total, 3), limit=share_min,
                          runs=len(runs)))
    if start / total < after:
        found.append(dict(kind='promise_early', t_start=round(start, 2), at=round(start / total, 3), limit=after))
    return found, True


def check(shots, captions=(), facts=(), budget=4.0, window=30.0, run_max=30.0, card_gap=0.0,
          budget_moving=10.0, immersive_max=60.0, immersive_limit=2, card_max=0.0, line_max=3.0,
          promise_share=0.2, promise_after=0.5):
    captions, facts = list(captions), list(facts)
    cards = [f for f in facts if not is_line(f)]
    found = (transitions(shots, captions, budget, budget_moving) + empty_windows(shots, captions, facts, window)
             + nobody_runs(shots, run_max, captions + [dict(start=f['start'], end=f['end']) for f in facts if is_line(f)],
                           immersive_max, immersive_limit)   # INFO-08: a one-line text counts as presence, a card does not
             + card_spacing(cards, card_gap) + card_lengths(cards, card_max) + line_lengths(facts, line_max))
    return found + promise(shots, promise_share, promise_after)[0]


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass
    p = argparse.ArgumentParser()
    p.add_argument('timeline', type=pathlib.Path)
    p.add_argument('--captions', type=pathlib.Path)
    p.add_argument('--captions-source-relative', action='store_true')
    p.add_argument('--facts', type=pathlib.Path)
    p.add_argument('--budget', type=float, default=4.0, help='TRN-03: graphics or a static picture')
    p.add_argument('--budget-moving', type=float, default=10.0, help='TRN-03: moving first-person passage shots')
    p.add_argument('--window', type=float, default=30.0)
    p.add_argument('--run', type=float, default=30.0, help='SCN-03: longest stretch without the user')
    p.add_argument('--immersive-max', type=float, default=60.0)
    p.add_argument('--immersive-limit', type=int, default=2)
    p.add_argument('--card-gap', type=float, default=0.0, help='INFO-02: minimum start-to-start gap (0 = only cards on screen together)')
    p.add_argument('--card-max', type=float, default=0.0, help='INFO-02: maximum card length (0 = no cap)')
    p.add_argument('--line-max', type=float, default=3.0, help='INFO-08: one-line text')
    p.add_argument('--promise-share', type=float, default=0.2, help='STORY-03: share of the runtime that pays off the title')
    p.add_argument('--promise-after', type=float, default=0.5, help='STORY-03: the promise segment starts after this share')
    p.add_argument('--json', action='store_true')
    p.add_argument('--strict', action='store_true', help='exit 1 on any finding (the old gate)')
    a = p.parse_args(argv)
    raw = json.loads(a.timeline.read_text(encoding='utf-8-sig'))
    shots = layout(raw)
    counts = overlay_counts(raw)
    captions = json.loads(a.captions.read_text(encoding='utf-8-sig')) if a.captions else []
    if a.captions_source_relative:
        captions = to_timeline(captions, shots)
    else:
        captions = sorted([dict(c, start=float(c['start']), end=float(c['end'])) for c in captions], key=lambda c: c['start'])
    facts = to_timeline(json.loads(a.facts.read_text(encoding='utf-8-sig')), shots) if a.facts else []
    found = check(shots, captions, facts, a.budget, a.window, a.run, a.card_gap, a.budget_moving,
                  a.immersive_max, a.immersive_limit, a.card_max, a.line_max, a.promise_share, a.promise_after)
    found += route_modes(raw)
    notes = []
    if not (a.captions or a.facts):
        notes.append('captions/facts not given: speech and card checks ran empty')
    report = dict(shots=len(shots), duration=round(shots[-1]['t_end'], 2), captions=len(captions),
                  cards=sum(1 for f in facts if not is_line(f)), lines=sum(1 for f in facts if is_line(f)),
                  strips=counts['strips'], chapter_titles=counts['titles'],
                  findings=found, note='; '.join(notes))
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f"{report['shots']} shots, {report['duration']} s; {len(found)} findings {report['note']}")
        for f in found:
            print('  ' + json.dumps(f, ensure_ascii=False))
    return 1 if (a.strict and found) else 0


if __name__ == '__main__':
    sys.exit(main())
