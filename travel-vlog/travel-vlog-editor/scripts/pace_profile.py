"""PACE-02: measure the pacing of a finished video (pacing-benchmarks.md, storytelling.md OPEN-05,
craft.md TALK-01, audio.md AUD-08).

usage: pace_profile.py <video.mp4> [--srt subs.srt] [--ass subs.ass] [--shots timeline.json | --cuts cuts.txt]
                       [--threshold 0.3] [--cards N] [--name 名字] [--json out.json]
       pace_profile.py --compare a.json b.json ...

Shot changes come from FFmpeg's scene score (select='gt(scene,T)' on a downscaled copy) unless --shots gives
the project's timeline / EDL (exact; the scene score misses cuts between similar shots, and missed the dissolves
of the retired render.py) or --cuts gives a saved list of cut times. Speech comes from the SRT when
given (the episode's own SRT, Bilibili CC, or a whisper transcript), else from the ASS (Talk + VO styles),
else from FFmpeg silencedetect on a band-passed copy (crude; the report says speech_source: silence).
--ass also reports the user's own voice share (Talk), the AI-narration share (VO), the overlay share and the
longest stretch without the user's voice. --cards is a manual count of info cards when known. No network,
nothing is written except --json, and every input file is checked before the first decode.
"""
import argparse, json, pathlib, re, statistics, subprocess, sys

TALK_STYLES = ('Talk', 'Caption')   # Talk: the project renderer; Caption: vlog.py compile. landscape.py writes everything as Base (labels, cards, titles too), so it is not speech by default
VO_STYLES = ('VO',)
OVERLAY_STYLES = ('PlaceJP', 'Place', 'Info', 'Card', 'Glass', 'Route', 'Chapter', 'ChapterSub', 'Note', 'Line')


def run(args):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, encoding='utf8', errors='replace')
    return r.stdout + r.stderr


def duration_of(video, ffprobe='ffprobe'):
    out = run([ffprobe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', video])
    return float(json.loads(out)['format']['duration'])


def scene_cuts(video, threshold=0.3, ffmpeg='ffmpeg'):
    out = run([ffmpeg, '-v', 'info', '-nostats', '-i', video, '-an',
               '-vf', f"scale=320:-2,select='gt(scene,{threshold})',showinfo", '-f', 'null', '-'])
    return sorted({round(float(m), 3) for m in re.findall(r'pts_time:\s*([0-9.]+)', out)})


def cuts_from_file(path):
    """One cut time per line (seconds), as written by an earlier scene pass."""
    out = set()
    for line in pathlib.Path(path).read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if line:
            out.add(round(float(line.split()[0]), 3))
    return sorted(out)


def shots_from_timeline(path):
    """Shot boundaries from the project's timeline.json / EDL / plan, laid out end to end.

    Accepts a list of shots (`dur` or `duration`, else `end` − `start`), {"shots": [...]},
    or the renderer's {"chapters": [{"segments": [...]}]} (each segment's `dur`). Returns the cut times
    between shots (the first shot's start and the last shot's end are not cuts)."""
    data = json.loads(pathlib.Path(path).read_text(encoding='utf-8-sig'))
    if isinstance(data, dict) and 'chapters' in data:
        data = [s for ch in data['chapters'] for s in ch.get('segments', [])]
    if isinstance(data, dict):
        data = data.get('shots') or data.get('segments')
    if not isinstance(data, list):
        raise ValueError('expected timeline.json, a plan list, {"shots": [...]} or {"chapters": [...]}')
    cuts, pos = [], 0.0
    for s in data:
        if 'dur' in s:
            d = float(s['dur'])
        elif 'duration' in s:
            d = float(s['duration'])
        else:
            d = float(s['end']) - float(s['start'])
        if d <= 0:
            continue
        if 'timeline' in s:
            pos = float(s['timeline'])
        pos += d
        cuts.append(round(pos, 3))
    return cuts[:-1]


def silence_speech(video, duration, ffmpeg='ffmpeg', noise='-30dB', min_silence=0.6):
    out = run([ffmpeg, '-v', 'info', '-nostats', '-i', video, '-vn',
               '-af', f'highpass=f=200,lowpass=f=3500,silencedetect=n={noise}:d={min_silence}', '-f', 'null', '-'])
    starts = [float(x) for x in re.findall(r'silence_start:\s*([0-9.]+)', out)]
    ends = [float(x) for x in re.findall(r'silence_end:\s*([0-9.]+)', out)]
    speech, t = [], 0.0
    for s, e in zip(starts, ends):
        if s > t:
            speech.append((t, s))
        t = e
    if t < duration:
        speech.append((t, duration))
    return speech


def srt_speech(path):
    text = pathlib.Path(path).read_text(encoding='utf-8-sig', errors='replace')
    pat = re.compile(r'(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)')
    out = []
    for m in pat.finditer(text):
        h, mi, s, ms, h2, mi2, s2, ms2 = (int(x) for x in m.groups())
        out.append((h * 3600 + mi * 60 + s + ms / 1000, h2 * 3600 + mi2 * 60 + s2 + ms2 / 1000))
    return sorted(out)


def _ass_time(t):
    h, m, s = t.strip().split(':')
    return int(h) * 3600 + int(m) * 60 + float(s)


def ass_events(path):
    """{style: [(start, end), ...]} from the Dialogue lines of an ASS file."""
    out = {}
    for line in pathlib.Path(path).read_text(encoding='utf-8-sig', errors='replace').splitlines():
        if not line.startswith('Dialogue:'):
            continue
        parts = line.split(',', 9)
        if len(parts) < 10:
            continue
        try:
            start, end = _ass_time(parts[1]), _ass_time(parts[2])
        except ValueError:
            continue
        if end > start:
            out.setdefault(parts[3].strip(), []).append((start, end))
    return out


def ass_groups(events, talk=TALK_STYLES, vo=VO_STYLES, overlay=OVERLAY_STYLES):
    def pick(styles):
        return sorted(iv for st in styles for iv in events.get(st, []))
    return dict(talk=pick(talk), vo=pick(vo), overlay=pick(overlay))


def merge(intervals, gap=1.0):
    out = []
    for a, b in sorted(intervals):
        if out and a - out[-1][1] <= gap:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def pct(values, q):
    if not values:
        return None
    v = sorted(values)
    i = min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))
    return round(v[i], 2)


def covered(intervals, duration):
    return min(duration, sum(min(duration, e) - max(0.0, s) for s, e in merge(intervals, 0.0) if e > 0 and s < duration))


def first_sustained_speech(speech, duration, gap=15.0, horizon=30.0):
    """Start of the first speech segment that is not followed by a `gap`-second silence within `horizon` s.

    A cold open of one line followed by a silent title and montage does not count; the body's first line does
    (storytelling.md OPEN-05). `speech` is merged."""
    for i, (s, e) in enumerate(speech):
        prev_end, ok = e, True
        for s2, e2 in speech[i + 1:]:
            if prev_end >= s + horizon:
                break
            if s2 - prev_end >= gap:
                ok = False
                break
            prev_end = e2
        else:
            if prev_end < s + horizon and duration - prev_end >= gap:
                ok = False
        if ok:
            return round(s, 2)
    return None


def metrics(duration, cuts, speech, cards=None, ass=None):
    cuts = [c for c in cuts if 0 < c < duration]
    edges = [0.0] + cuts + [duration]
    shots = [(a, b) for a, b in zip(edges, edges[1:]) if b > a]
    speech = merge(speech)

    def overlap(a, b):
        return sum(max(0.0, min(b, e) - max(a, s)) for s, e in speech)

    talk_shots = [b - a for a, b in shots if overlap(a, b) > 0.5 * (b - a)]
    other_shots = [b - a for a, b in shots if overlap(a, b) <= 0.5 * (b - a)]
    lengths = [b - a for a, b in shots]
    longest = max(shots, key=lambda s: s[1] - s[0]) if shots else (0, 0)
    per_minute = []
    for m in range(int(duration // 60) + (1 if duration % 60 else 0)):
        per_minute.append(sum(1 for c in cuts if m * 60 <= c < (m + 1) * 60))
    longest_talk = 0.0
    for s, e in speech:
        inner = [s] + [c for c in cuts if s < c < e] + [e]
        longest_talk = max(longest_talk, max(b - a for a, b in zip(inner, inner[1:])))
    gaps = [b[0] - a[1] for a, b in zip(speech, speech[1:])]
    events = sorted({0.0, duration, *cuts, *[t for s in speech for t in s]})
    quiet, quiet_at = 0.0, 0.0
    for a, b in zip(events, events[1:]):
        if overlap(a, b) == 0 and b - a > quiet:
            quiet, quiet_at = b - a, a
    total_speech = sum(e - s for s, e in speech)
    out = dict(
        duration_s=round(duration, 2), cuts=len(cuts), shots=len(shots),
        first_speech_s=round(speech[0][0], 2) if speech else None,
        first_sustained_speech_s=first_sustained_speech(speech, duration),
        cuts_first_30s=sum(1 for c in cuts if c < 30),
        cuts_per_min=round(len(cuts) / (duration / 60), 2) if duration else None,
        cuts_per_minute_series=per_minute,
        asl_s=round(statistics.mean(lengths), 2) if lengths else None,
        asl_talk_s=round(statistics.mean(talk_shots), 2) if talk_shots else None,
        asl_non_talk_s=round(statistics.mean(other_shots), 2) if other_shots else None,
        shot_len_p50=pct(lengths, 0.5), shot_len_p90=pct(lengths, 0.9),
        longest_shot_s=round(longest[1] - longest[0], 2), longest_shot_at=round(longest[0], 2),
        talk_share=round(total_speech / duration, 3) if duration else None,
        longest_talk_without_cut_s=round(longest_talk, 2),
        speech_gap_p50=pct(gaps, 0.5), speech_gap_p90=pct(gaps, 0.9),
        longest_quiet_s=round(quiet, 2), longest_quiet_at=round(quiet_at, 2),
        cards_per_min=round(cards / (duration / 60), 2) if cards is not None and duration else None,
    )
    if ass is not None and duration:
        talk = merge(ass.get('talk', []), 0.0)
        edges_t = [0.0] + [t for s in talk for t in s] + [duration]
        no_talk = max((b - a for a, b in zip(edges_t[0::2], edges_t[1::2])), default=duration)
        out.update(
            own_voice_share=round(covered(ass.get('talk', []), duration) / duration, 3),
            vo_share=round(covered(ass.get('vo', []), duration) / duration, 3),
            overlay_share=round(covered(ass.get('overlay', []), duration) / duration, 3),
            longest_no_own_voice_s=round(no_talk, 2),
        )
    return out


COLUMNS = ['duration_s', 'first_speech_s', 'first_sustained_speech_s', 'cuts_first_30s', 'cuts_per_min', 'asl_s',
           'asl_talk_s', 'asl_non_talk_s', 'shot_len_p50', 'shot_len_p90', 'longest_shot_s', 'talk_share',
           'longest_talk_without_cut_s', 'speech_gap_p50', 'speech_gap_p90', 'longest_quiet_s', 'cards_per_min',
           'own_voice_share', 'vo_share', 'overlay_share', 'longest_no_own_voice_s']


def compare(reports):
    names = [r.get('name', f'#{i}') for i, r in enumerate(reports)]
    rows = ['| metric | ' + ' | '.join(names) + ' |', '|---|' + '---|' * len(names)]
    for k in COLUMNS:
        if not any(r.get(k) is not None for r in reports):
            continue
        rows.append(f'| {k} | ' + ' | '.join('' if r.get(k) is None else str(r[k]) for r in reports) + ' |')
    return '\n'.join(rows)


def _styles(text, default):
    return tuple(s.strip() for s in text.split(',') if s.strip()) if text else default


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass
    p = argparse.ArgumentParser()
    p.add_argument('video', nargs='?', type=pathlib.Path)
    p.add_argument('--srt', type=pathlib.Path)
    p.add_argument('--ass', type=pathlib.Path, help='the compiled subtitle file: own voice (Talk), AI narration (VO), overlays')
    p.add_argument('--shots', type=pathlib.Path, help='timeline.json / edl.json: shot boundaries instead of scene detection')
    p.add_argument('--cuts', type=pathlib.Path, help='a saved list of cut times (one per line) instead of scene detection')
    p.add_argument('--threshold', type=float, default=0.3, help='FFmpeg scene score that counts as a cut')
    p.add_argument('--cards', type=int, help='manual count of info cards')
    p.add_argument('--talk-styles', default='', help='ASS styles that are the user\'s own voice (default Talk)')
    p.add_argument('--vo-styles', default='', help='ASS styles that are AI narration (default VO)')
    p.add_argument('--overlay-styles', default='', help='ASS styles that are structural overlays')
    p.add_argument('--name')
    p.add_argument('--ffmpeg', default='ffmpeg')
    p.add_argument('--ffprobe', default='ffprobe')
    p.add_argument('--json', type=pathlib.Path)
    p.add_argument('--compare', nargs='+', type=pathlib.Path)
    a = p.parse_args(argv)
    if a.compare:
        print(compare([json.loads(f.read_text(encoding='utf-8-sig')) for f in a.compare]))
        return 0
    if not a.video:
        p.error('a video or --compare is required')
    for f in (a.video, a.srt, a.ass, a.shots, a.cuts):
        if f is not None and not f.exists():
            p.error(f'{f} does not exist')
    if a.json and a.json.exists():
        p.error(f'{a.json} exists; choose a new name (outputs are never overwritten)')
    duration = duration_of(a.video, a.ffprobe)
    if a.shots:
        cuts, cut_source = shots_from_timeline(a.shots), 'timeline'
    elif a.cuts:
        cuts, cut_source = cuts_from_file(a.cuts), 'file'
    else:
        cuts, cut_source = scene_cuts(a.video, a.threshold, a.ffmpeg), 'scene'
    ass = None
    if a.ass:
        ass = ass_groups(ass_events(a.ass), _styles(a.talk_styles, TALK_STYLES), _styles(a.vo_styles, VO_STYLES),
                         _styles(a.overlay_styles, OVERLAY_STYLES))
    if a.srt:
        speech, source = srt_speech(a.srt), 'srt'
    elif ass is not None and (ass['talk'] or ass['vo']):
        speech, source = sorted(ass['talk'] + ass['vo']), 'ass'
    else:
        speech, source = silence_speech(a.video, duration, a.ffmpeg), 'silence'
    report = dict(name=a.name or a.video.name, video=str(a.video), speech_source=source, cut_source=cut_source,
                  scene_threshold=a.threshold if cut_source == 'scene' else None,
                  **metrics(duration, cuts, speech, a.cards, ass))
    if a.json:
        with a.json.open('x', encoding='utf8') as stream:
            stream.write(json.dumps(report, ensure_ascii=False, indent=1))
    print(compare([report]))
    if source == 'silence':
        print('speech_source: silence (silencedetect is crude; prefer --srt or --ass)')
    if cut_source == 'scene':
        print('cut_source: scene (cuts between similar shots are missed; use --shots for the project\'s own renders)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
