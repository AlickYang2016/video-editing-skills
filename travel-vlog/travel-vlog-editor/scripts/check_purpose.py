"""SEL-06 / SEL-07 / SEL-08 / CUT-06: what each tagged shot is for, as notes (footage-catalog.md, cutting.md, craft.md).

usage: check_purpose.py <edl.json | plan.json> [--talk-max 12] [--establish-max 4] [--establish-talk-max 8] [--json]

Accepts the skill's plan (a list of shots or {"shots": [...]}) and the renderer's EDL
({"chapters": [{"segments": [...]}]}). Per shot it reads `purpose`, `angle`, `scene`, `rating`,
`reason`, `mode`, `person` and `cutaway`. Findings:
  no_purpose           shot without a purpose (or with an unknown one)
  no_scene             shot without a `scene` (check_pace.py needs it for the transition budget)
  same_purpose_angle   two consecutive shots with the same purpose and the same angle (talk, climax and
                       hold are exempt; shots without an `angle` cannot be compared, their count is reported)
  low_rating_no_reason rating <= 2 and no reason (shots without a `rating` are counted, not judged)
  talk_no_cutaway      a talk shot longer than --talk-max seconds without a cutaway, or whose first
                       cutaway starts later than --talk-max, or "face" without a reason; "camera_move"
                       (the picture pans, pushes or walks with the words) counts as a cutaway (per-shot
                       approximation of CUT-06; continuous speech across shots is read from
                       pace_profile.py's longest_talk_without_cut_s)
  establish_over_4s    an establish shot longer than --establish-max (4 s) without a reason, or longer than
                       --establish-talk-max (8 s) when the user speaks over it (`mode: talk` or
                       `person: true`); the finding carries the `limit` it applied (SCN-04)
The scene_coverage table lists the purposes used per scene (SEL-08: `ok` is true when at least three of
establish / subject / detail / reaction are present; a reference to glance at, not a requirement).
Every finding is a note for the editor to read and judge (qa.md); a missing tag (purpose, scene, angle, rating) means
that shot was not checked, never that it failed. The seconds are defaults, not limits. Exit code 0; --strict exits 1
on any finding (the old gate).
"""
import argparse, json, pathlib, sys

PURPOSES = ('establish', 'subject', 'detail', 'reaction', 'talk', 'passage', 'climax', 'hold')
GRAMMAR = ('establish', 'subject', 'detail', 'reaction')


def shots(data):
    out = []
    if isinstance(data, dict) and 'chapters' in data:
        for c, ch in enumerate(data['chapters']):
            for s in ch.get('segments', []):
                if s.get('image'):
                    continue
                d = dict(s)
                d['duration'] = float(s.get('dur', 0))
                d.setdefault('scene', ch.get('scene', ch.get('title', f'chapter {c}')))
                d['where'] = f"chapter {c} segment {len(out)}"
                out.append(d)
        return out
    if isinstance(data, dict):
        data = data.get('shots')
    if not isinstance(data, list):
        raise ValueError('expected a plan list, {"shots": [...]} or {"chapters": [...]}')
    for n, s in enumerate(data):
        d = dict(s)
        d['duration'] = float(s.get('end', 0)) - float(s.get('start', 0))
        d['where'] = f'shot {n}'
        out.append(d)
    return out


def check(items, talk_max=12.0, establish_max=4.0, establish_talk_max=8.0):
    findings, coverage = [], {}
    prev = None
    unchecked = dict(no_angle=0, no_rating=0)
    for s in items:
        purpose = s.get('purpose')
        if purpose not in PURPOSES:
            findings.append(dict(kind='no_purpose', where=s['where'], purpose=purpose))
        if s.get('scene') in (None, ''):
            findings.append(dict(kind='no_scene', where=s['where']))
        if s.get('angle') is None:
            unchecked['no_angle'] += 1
        if s.get('rating') is None:
            unchecked['no_rating'] += 1
        scene = s.get('scene') or '(no scene)'
        coverage.setdefault(scene, set())
        if purpose in PURPOSES:
            coverage[scene].add(purpose)
        if prev is not None and purpose in PURPOSES and prev.get('purpose') == purpose \
                and prev.get('angle') is not None and prev.get('angle') == s.get('angle') \
                and purpose not in ('talk', 'climax', 'hold'):
            findings.append(dict(kind='same_purpose_angle', where=s['where'], previous=prev['where'],
                                 purpose=purpose, angle=s.get('angle')))
        rating = s.get('rating')
        if rating is not None and float(rating) <= 2 and not s.get('reason'):
            findings.append(dict(kind='low_rating_no_reason', where=s['where'], rating=rating))
        is_talk = s.get('mode') == 'talk' or purpose == 'talk'
        cutaway = s.get('cutaway')
        if is_talk and s['duration'] > talk_max:
            if not cutaway:
                findings.append(dict(kind='talk_no_cutaway', where=s['where'], duration=round(s['duration'], 2)))
            elif cutaway == 'face':
                if not s.get('reason'):
                    findings.append(dict(kind='talk_no_cutaway', where=s['where'], duration=round(s['duration'], 2),
                                         note='cutaway "face" needs a reason'))
            elif cutaway == 'camera_move':
                pass  # the picture moves with the words (CUT-06); the reviewer confirms it on the contact sheet
            else:
                ats = [float(c.get('at', 0)) for c in cutaway] if isinstance(cutaway, list) else []
                if not ats or min(ats) > talk_max:
                    findings.append(dict(kind='talk_no_cutaway', where=s['where'], duration=round(s['duration'], 2),
                                         note=f'first cutaway at {min(ats) if ats else None} s, later than {talk_max} s'))
        if purpose == 'establish':
            limit = establish_talk_max if (is_talk or s.get('person')) else establish_max
            if s['duration'] > limit and not s.get('reason'):
                findings.append(dict(kind='establish_over_4s', where=s['where'], duration=round(s['duration'], 2), limit=limit))
        prev = s
    table = {scene: dict(purposes=sorted(p), grammar=len(p & set(GRAMMAR)),
                         ok=len(p & set(GRAMMAR)) >= 3) for scene, p in coverage.items()}
    table['_unchecked'] = unchecked
    return findings, table


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('plan', type=pathlib.Path)
    p.add_argument('--talk-max', type=float, default=12.0, help='talk seconds without a cutaway before a note (CUT-06, default 12)')
    p.add_argument('--establish-max', type=float, default=4.0, help='silent establishing shot (SCN-04)')
    p.add_argument('--establish-talk-max', type=float, default=8.0, help='establishing shot with the user speaking over it (SCN-04)')
    p.add_argument('--json', action='store_true')
    p.add_argument('--strict', action='store_true', help='exit 1 on any finding (the old gate)')
    a = p.parse_args(argv)
    items = shots(json.loads(a.plan.read_text(encoding='utf-8-sig')))
    findings, table = check(items, a.talk_max, a.establish_max, a.establish_talk_max)
    unchecked = table.pop('_unchecked')
    report = dict(shots=len(items), findings=findings, scene_coverage=table, unchecked=unchecked)
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f"{len(items)} shots; {len(findings)} findings; not comparable: {unchecked['no_angle']} without angle, "
              f"{unchecked['no_rating']} without rating")
        for f in findings:
            print('  ' + json.dumps(f, ensure_ascii=False))
        for scene, row in table.items():
            flag = '' if row['ok'] else '  <- fewer than 3 of establish/subject/detail/reaction: explain in the delivery note'
            print(f"  scene {scene}: {', '.join(row['purposes']) or '-'}{flag}")
    return 1 if (a.strict and findings) else 0


if __name__ == '__main__':
    sys.exit(main())
