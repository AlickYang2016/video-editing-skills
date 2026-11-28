"""PLACE-07, INFO-03, INFO-04 and CUT-08 on a finished episode: what is said should agree with what is shown.

usage: check_speech.py <subs.ass> [--places places.json] [--cuts cuts.json --words words.json] [--late 1.0] [--after 1.5] [--json]

Reads the compiled ASS of the episode (timeline-relative). Styles are grouped by name, as check_overlap.py
does: a style containing "Talk" or "VO" is speech, "Card" an info card, "Place" a place label.

- PLACE-07 `place_said_elsewhere`: a place label is up while speech within 15 s of its start names another
  place from places.json and never this one (e.g. the Old Port label over "this is Saint-Charles station").
  places.json: {"<label text>": {"zh": ..., "aliases": [...]}, ...} as in project state; every key, `zh`
  and alias counts as a name of that place.
- INFO-03 `card_before_said`: a card whose title names something (a Latin word of 3+ letters or a quoted /
  bracketed name in its first line) that the speech says within the 40 s around the card, but the card
  starts before the line that says it has ended.
- INFO-04 `question_no_card`: a spoken fact question (ends with ？/?, and asks about a number, a rank, a
  superlative or a year) with no card starting in the 30 s after it.
- INFO-07 `question_card_late`: the first card after such a question starts more than --late s (1.0) after the
  question's line has ended, or, when another card is still on screen then (the INFO-02 queue), more than --late s
  after that card has gone.
- CUT-08 `voice_at_cut` (needs --cuts and --words): a word of the source's own transcript spans a talk
  shot's out point or starts within --after s (1.5, the CUT-09 window) after it. cuts.json: [{"source": clip, "out": source seconds,
  "t": timeline seconds, "clip_end": true|false}, ...], one per talk shot followed by a different shot;
  words.json: {source: [[start, end, text], ...]} from a transcript run with VAD off (audio.md AUD-03), so
  mumbled and foreign words are in it. A cut where the camera stopped (`clip_end`) is reported, not failed.
  `inside_word: true` marks a cut that lands inside a word (a word spans the out point); false means the next word
  only starts within the window, i.e. the breath after the line is short.

Outcomes (qa.md): broken, exit 1: `place_said_elsewhere` (the label contradicts what the creator says) and `voice_at_cut`
with `inside_word: true` (the creator's line is cut off). Notes for the editor: card_before_said, question_no_card,
question_card_late and voice_at_cut without inside_word. Not checked: `note` (an input was not given) and `no_words`.
--strict exits 1 on every finding except clip_end and note (the old gate).
"""
import argparse, json, re, sys

GENERIC = ('我们', '你们', '他们', '这个', '那个', '就是', '一个', '现在', '世界', '可以', '不是', '还是', '的', '了', '是')   # too common to name a thing
QUESTION_HINT = re.compile(r'(多少|几[个年岁层号]|第[一二三四五六七八九十几]|前[一二三四五六七八九十]|最[大高长老早多]|世界|哪一?年|多大|多高|多长|多远|多久|多重)')


def ts(s):
    h, m, sec = s.split(':')
    return int(h) * 3600 + int(m) * 60 + float(sec)


def plain(text):
    text = re.sub(r'\{[^}]*\}', '', text)
    return text.replace('\\N', '\n').replace('\\n', '\n').strip()


def read_ass(path):
    """Dialogue events as dicts: start, end, style, text (override tags removed; drawings dropped)."""
    out = []
    for line in open(path, encoding='utf-8-sig'):
        if not line.startswith('Dialogue:'):
            continue
        p = line.split(',', 9)
        if len(p) < 10:
            continue
        raw = p[9].rstrip('\n')
        if re.search(r'\\p[1-9]', raw):
            continue
        out.append(dict(start=ts(p[1]), end=ts(p[2]), style=p[3], text=plain(raw)))
    return out


def kind(style):
    s = style.lower()
    if 'talk' in s or s == 'vo' or s.startswith('vo'):
        return 'speech'
    if 'card' in s:
        return 'card'
    if 'place' in s:
        return 'place'
    return 'other'


def names(places):
    """{place key: [names]} from a places.json-like mapping."""
    out = {}
    for k, v in (places or {}).items():
        n = {k, *re.split(r'\s*[·・]\s*', k)}
        if isinstance(v, dict):
            n |= {v.get('zh', '')} | set(v.get('aliases', []))
        out[k] = {x for x in n if x and len(x) >= 2}
    count = {}
    for ns in out.values():
        for x in ns:
            count[x] = count.get(x, 0) + 1
    return {k: sorted(x for x in ns if count[x] == 1) for k, ns in out.items()}   # a city shared by many labels names none of them


def first_line(text):
    return text.split('\n')[0]


def card_terms(title):
    """Latin words of 3+ letters and every 2-4 character run of Chinese in the card's first line."""
    terms = {t for t in re.findall(r'[A-Za-z][A-Za-z\-]{2,}', title) if t.lower() not in {'the', 'and', 'for'}}
    for run in re.findall(r'[㐀-鿿]+', title):
        terms |= {run[i:i + n] for n in (2, 3, 4) for i in range(len(run) - n + 1)}
    return {t for t in terms if not any(g in t for g in GENERIC)}


def check_places(events, places):
    nm = names(places)
    speech = [e for e in events if kind(e['style']) == 'speech']
    labels, seen = [], set()
    for e in events:
        if kind(e['style']) != 'place':
            continue
        for k, ns in nm.items():
            if any(n == e['text'] for n in ns) and (k, round(e['start'])) not in seen:
                seen.add((k, round(e['start']))); labels.append((e['start'], k))
    found = []
    for t, k in labels:
        near = ' '.join(s['text'] for s in speech if abs(s['start'] - t) <= 15)
        if not near or any(n in near for n in nm[k]):
            continue
        other = [o for o, ns in nm.items() if o != k and any(n in near for n in ns)]
        if other:
            found.append(dict(status='place_said_elsewhere', t=round(t, 2), label=k, said=other))
    return found


def check_cards(events, late=1.0):
    speech = [e for e in events if kind(e['style']) == 'speech']
    cards = sorted({(e['start'], e['end'], first_line(e['text'])) for e in events if kind(e['style']) == 'card'})
    out = []
    starts, spans = [], []
    for c0, c1, title in cards:
        if starts and abs(starts[-1] - c0) < 0.05:
            spans[-1] = (spans[-1][0], max(spans[-1][1], c1))
            continue   # several lines of one card
        starts.append(c0); spans.append((c0, c1))
        for term in sorted(card_terms(title), key=len, reverse=True):   # a name first said only after the card is up
            said = [s for s in speech if term.lower() in s['text'].lower() and abs(s['start'] - c0) <= 40]
            if said and all(c0 < s['end'] for s in said):
                out.append(dict(status='card_before_said', t=round(c0, 2), card=title, term=term, said_at=round(said[0]['start'], 2)))
                break
    for s in speech:
        q = s['text'].split('\n')[0]
        if re.search(r'[？?]\s*$', q) and QUESTION_HINT.search(q):
            after = sorted(c for c in starts if s['start'] <= c <= s['end'] + 30)
            if not after:
                out.append(dict(status='question_no_card', t=round(s['start'], 2), line=q))
            else:
                ready = s['end']   # INFO-02 queue: a card already on screen when the question ends goes first
                for c0, c1 in spans:
                    if c0 < after[0] and c0 <= ready + late and c1 > ready:
                        ready = c1
                if after[0] > ready + late:
                    out.append(dict(status='question_card_late', t=round(s['start'], 2), line=q, card_at=round(after[0], 2),
                                    ready_at=round(ready, 2), limit=late))
    return out


def check_cuts(cuts, words, after=1.5):
    """cuts: [{"source", "out", "t", "clip_end"}]; words: {source: [[start, end, text], ...]} from a no-VAD,
    word-timestamp transcript of the source. A word that spans the out point or starts within `after` s of it
    means the line was still going (energy alone cannot tell a voice from harbour wind or a crowd)."""
    out = []
    for c in cuts:
        ws = words.get(c['source'])
        if ws is None:
            out.append(dict(status='no_words', source=c['source'])); continue
        hit = [w for w in ws if w[0] < c['out'] + after and w[1] > c['out'] - 0.05 and str(w[2]).strip()]
        if hit:
            out.append(dict(status='clip_end' if c.get('clip_end') else 'voice_at_cut', t=c.get('t'), source=c['source'],
                            out=c['out'], next_words=''.join(str(w[2]) for w in hit[:6]),
                            inside_word=any(w[0] < c['out'] < w[1] - 0.05 for w in hit)))
    return out


def broken(f):
    """The findings qa.md counts as broken: a label contradicted by the creator's words, a cut inside a word."""
    return f['status'] == 'place_said_elsewhere' or (f['status'] == 'voice_at_cut' and f.get('inside_word'))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('ass')
    ap.add_argument('--places')
    ap.add_argument('--cuts')
    ap.add_argument('--words')
    ap.add_argument('--late', type=float, default=1.0, help='INFO-07: seconds after a question after which its card counts as late (a note)')
    ap.add_argument('--after', type=float, default=1.5, help='CUT-08: a word starting within this many seconds after an out point')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--strict', action='store_true', help='exit 1 on every finding except clip_end and note (the old gate)')
    a = ap.parse_args(argv)
    ev = read_ass(a.ass)
    found = check_cards(ev, a.late)
    if a.places:
        found += check_places(ev, json.load(open(a.places, encoding='utf-8')))
    else:
        found.append(dict(status='note', text='no places.json: PLACE-07 not checked'))
    if a.cuts and a.words:
        found += check_cuts(json.load(open(a.cuts, encoding='utf-8')), json.load(open(a.words, encoding='utf-8')), a.after)
    else:
        found.append(dict(status='note', text='no --cuts/--words: CUT-08 not checked'))
    fail = [f for f in found if (f['status'] not in ('clip_end', 'note') if a.strict else broken(f))]
    if a.json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
    else:
        for f in found:
            print(json.dumps(f, ensure_ascii=False))
        print(f'{len(fail)} broken' + (' (strict)' if a.strict else ''))
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main())
