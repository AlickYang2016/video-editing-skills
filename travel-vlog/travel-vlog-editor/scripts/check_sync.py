"""SUB-07: subtitle sync on the FINISHED video, minute by minute.

usage: check_sync.py <final.mp4> <subs.ass> [--style Talk] [--json]

For each talk subtitle line (ASS style `Talk` by default) it finds the voice onset Silero VAD hears on the final
mix closest to the line's start (within 1.0 s before to 1.5 s after) and records lag = line start - voice onset
(negative = the line leads the voice, which is what SUB-01 asks for). An onset before the previous line's end
(minus 0.3 s) belongs to that line: a line that continues the same stretch of speech has no onset of its own and
is listed as `continuous`, not measured.

Problems it lists:
- drift: the mean lag of the last third of matched lines is more than 0.30 s above the first third
  (subtitles slowly falling behind: the SUB-06 symptom raised in review). Broken: exit 1.
- late_minute: a minute's mean lag is above +0.10 s (subtitles late on average there). A note to look at.
- not_certified: fewer than half the talk lines (or none) found a voice onset: sync was not checked, not a failure.
Exit code 1 only for drift; --strict exits 1 on any problem (the old gate).
"""
import argparse, json, subprocess, sys

LATE, DRIFT, BEFORE, AFTER, MIN_SHARE, CONT = 0.10, 0.30, 1.0, 1.5, 0.5, 0.3


def ass_time(t):
    h, m, s = t.split(':')
    return int(h) * 3600 + int(m) * 60 + float(s)


def talk_lines(ass_text, style='Talk'):
    """(start, end) of every Dialogue line with the given style."""
    fmt, out = None, []
    for line in ass_text.splitlines():
        if line.startswith('Format:') and fmt is None and 'Start' in line and 'Text' in line:
            fmt = [x.strip() for x in line[7:].split(',')]
        elif line.startswith('Dialogue:'):
            f = fmt or ['Layer', 'Start', 'End', 'Style', 'Name', 'MarginL', 'MarginR', 'MarginV', 'Effect', 'Text']
            parts = line[9:].split(',', len(f) - 1)
            row = dict(zip(f, (p.strip() for p in parts)))
            if row.get('Style') == style:
                out.append((ass_time(row['Start']), ass_time(row['End'])))
    return sorted(out)


def match(lines, onsets):
    """One row per line: its start, the onset matched and the lag, or the reason it was not measured."""
    rows, prev_end = [], None
    for s, e in lines:
        lo = s - BEFORE if prev_end is None else max(s - BEFORE, prev_end - CONT)
        near = [o for o in onsets if lo <= o <= s + AFTER]
        if near:
            o = min(near, key=lambda o: abs(s - o))
            rows.append({'start': s, 'onset': round(o, 3), 'lag': round(s - o, 3)})
        else:
            cont = prev_end is not None and s - prev_end < CONT
            rows.append({'start': s, 'status': 'continuous' if cont else 'no_onset'})
        prev_end = e
    return rows


def judge(rows):
    m_rows = [r for r in rows if 'lag' in r]
    report = {'lines': len(rows), 'matched': len(m_rows), 'per_line': rows, 'minutes': [], 'problems': []}
    if not rows or len(m_rows) < MIN_SHARE * len(rows):
        report['problems'].append({'status': 'not_certified', 'why': f'{len(m_rows)} of {len(rows)} talk lines matched a voice onset'})
        return report
    by_min = {}
    for s, lag in ((r['start'], r['lag']) for r in m_rows):
        by_min.setdefault(int(s // 60), []).append(lag)
    for m in sorted(by_min):
        mean = sum(by_min[m]) / len(by_min[m])
        report['minutes'].append({'minute': m, 'n': len(by_min[m]), 'mean_lag': round(mean, 3)})
        if mean > LATE:
            report['problems'].append({'status': 'late_minute', 'minute': m, 'mean_lag': round(mean, 3)})
    k = len(m_rows) // 3
    if k:
        first = sum(r['lag'] for r in m_rows[:k]) / k
        last = sum(r['lag'] for r in m_rows[-k:]) / k
        report['drift'] = round(last - first, 3)
        if last - first > DRIFT:
            report['problems'].append({'status': 'drift', 'first_third': round(first, 3), 'last_third': round(last, 3)})
    return report


def voice_onsets(video):
    from faster_whisper.vad import get_speech_timestamps, VadOptions
    import numpy as np
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', video, '-vn', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        sys.exit(f'check_sync: cannot decode the audio of {video}: {r.stderr.decode(errors="replace").strip()[:200]}')
    au = np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768
    return [x['start'] / 16000 for x in get_speech_timestamps(au, VadOptions(threshold=0.5, min_silence_duration_ms=200, speech_pad_ms=0))]


def exit_code(report, strict=False):
    """1 when subtitles drift later (broken); with strict, on any problem."""
    return 1 if any(p['status'] == 'drift' or strict for p in report['problems']) else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('video'); ap.add_argument('ass')
    ap.add_argument('--style', default='Talk'); ap.add_argument('--json', action='store_true')
    ap.add_argument('--strict', action='store_true', help='exit 1 on any problem (the old gate)')
    a = ap.parse_args(argv)
    lines = talk_lines(open(a.ass, encoding='utf-8-sig').read(), a.style)
    report = judge(match(lines, voice_onsets(a.video)))
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        for m in report['minutes']:
            print(f"{m['minute']:>3} min  n={m['n']:<3} mean lag {m['mean_lag']:+.2f} s")
        print(f"matched {report['matched']}/{report['lines']}, drift {report.get('drift', 'n/a')}")
        for p in report['problems']:
            print('BROKEN' if p['status'] == 'drift' else 'NOT_CHECKED' if p['status'] == 'not_certified' else 'NOTE', p)
    sys.exit(exit_code(report, a.strict))


if __name__ == '__main__':
    main()
