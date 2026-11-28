"""SUB-01/02 and INFO-01: talk subtitles start with the voice, and info cards wait for their subject.

usage: check_timing.py <captions.json> [--onsets onsets.json] [--facts facts.json] [--languages zh,en] [--json]
       check_timing.py --measure <voice.wav>     (prints voice onsets of one voice stem, in seconds)

- captions.json: the project's talk captions (source-relative `source`, `start`, `end`, `zh`; cutting.md SUB-01).
- onsets.json: {"<source>": [onset seconds, ...]} measured on each source's voice stem (audio.md AUD-01) with
  --measure. Without it only the length check (SUB-02) runs, and the report says so.
- facts.json: info cards (source-relative `source`, `start`, `end`). Each needs `info_at`, the source time at
  which the thing it explains is first on screen (storytelling.md INFO-01).

Statuses (notes for the editor, qa.md): subtitle_stretch (SUB-02), early_start (SUB-01: voice starts more than 0.8 s
after the line appears), info_early (INFO-01). Not checked (missing data, never a failure): no_onset (onsets.json has
no voice onset inside the line), no_info_at (the card does not say when its subject is on screen). The seconds are
defaults. Subtitles drifting later and later is check_sync.py's job on the finished file. Exit code 0; --strict exits 1
when any line or card is not ok (the old gate).
"""
import argparse, json, pathlib, re, struct, sys, wave

PER_CHAR, BASE, QA_SLACK = 0.35, 1.2, 0.6  # cap = 0.35 s/char + 1.2 s; QA fails beyond cap + 0.6 s
LEAD, EARLY = 0.1, 0.8  # SUB-01: VAD finds soft onsets late, so only a gap over 0.8 s means the line is early


def chars(text):
    """Spoken length: CJK characters count one each, Latin words one each; punctuation and spaces none."""
    text = str(text or '')
    return len(re.findall(r'[぀-ヿ㐀-鿿]', text)) + len(re.findall(r'[A-Za-z0-9]+', text))


def cap(text):
    return PER_CHAR * chars(text) + BASE


def spoken(cue, languages=('zh', 'ja', 'en', 'fr')):
    """The text the cap is measured on: Chinese when present, else the first configured language that has text."""
    return next((cue[l] for l in ('zh', *languages) if cue.get(l)), '')


def voice_onsets(samples, rate, frame=0.02, threshold_db=-35.0, min_gap=0.3):
    """Onsets on a voice stem: a frame above threshold after at least min_gap seconds below it."""
    n = max(1, int(rate * frame))
    peak = max((abs(s) for s in samples), default=0) or 1
    level = 10 ** (threshold_db / 20) * peak
    out, quiet = [], min_gap
    for i in range(0, len(samples), n):
        chunk = samples[i:i + n]
        rms = (sum(s * s for s in chunk) / len(chunk)) ** 0.5 if chunk else 0
        if rms >= level:
            if quiet >= min_gap:
                out.append(round(i / rate, 3))
            quiet = 0.0
        else:
            quiet += frame
    return out


def read_wav(path):
    with wave.open(str(path), 'rb') as w:
        if w.getsampwidth() != 2:
            raise ValueError('voice stem must be 16-bit PCM WAV')
        ch, rate, raw = w.getnchannels(), w.getframerate(), w.readframes(w.getnframes())
    data = struct.unpack('<%dh' % (len(raw) // 2), raw)
    return list(data[::ch]), rate


def check_captions(caps, onsets=None, languages=('zh', 'ja', 'en', 'fr')):
    rows = []
    for c in caps:
        dur, limit = c['end'] - c['start'], cap(spoken(c, languages))
        row = dict(kind='caption', source=c['source'], start=c['start'], end=c['end'], text=spoken(c, languages),
                   duration=round(dur, 2), limit=round(limit, 2), status='ok')
        if dur > limit + QA_SLACK:
            row['status'] = 'subtitle_stretch'
        if onsets is not None:
            inside = [t for t in onsets.get(c['source'], []) if c['start'] - LEAD - 0.2 <= t < c['end']]
            if not inside:
                row['status'] = 'no_onset' if row['status'] == 'ok' else row['status']  # no voice evidence: not certified
            else:
                row['voice_onset'] = inside[0]
                if inside[0] - c['start'] > EARLY and row['status'] == 'ok':
                    row['status'] = 'early_start'
        rows.append(row)
    return rows


def check_facts(facts):
    rows = []
    for f in facts:
        row = dict(kind='card', source=f.get('source'), start=f.get('start'), text=f.get('zh'), status='ok')
        at = f.get('info_at')
        if at is None:
            row['status'] = 'no_info_at'
        else:
            row['info_at'] = at
            if f['start'] < float(at) - 0.2:
                row['status'] = 'info_early'
        rows.append(row)
    return rows


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('captions', nargs='?')
    p.add_argument('--onsets'); p.add_argument('--facts'); p.add_argument('--measure')
    p.add_argument('--languages', default='zh,ja,en,fr', help="the project's config languages, in order (as vlog.py uses them)")
    p.add_argument('--json', action='store_true')
    p.add_argument('--strict', action='store_true', help='exit 1 when any line or card is not ok (the old gate)')
    a = p.parse_args(argv)
    if a.measure:
        print(json.dumps(voice_onsets(*read_wav(a.measure))))
        return 0
    if not a.captions:
        p.error('captions.json is required')
    load = lambda f: json.loads(pathlib.Path(f).read_text(encoding='utf-8-sig'))
    onsets = load(a.onsets) if a.onsets else None
    rows = check_captions(load(a.captions), onsets, tuple(a.languages.split(','))) + (check_facts(load(a.facts)) if a.facts else [])
    bad = [r for r in rows if r['status'] != 'ok']
    if a.json:
        print(json.dumps(dict(rows=rows, failures=len(bad), onsets_checked=onsets is not None), ensure_ascii=False, indent=1))
    else:
        for r in bad:
            print(f"{r['status']:16} {r['source']} {r['start']:.2f}s {r.get('text') or ''}")
        if onsets is None:
            print('no onsets.json: SUB-01 voice-onset check NOT run, only lengths')
        print(f'{len(rows)} lines/cards, {len(bad)} to look at')
    return 1 if (a.strict and bad) else 0


if __name__ == '__main__':
    sys.exit(main())
