"""Evidence exports only. No media processing and no inferred speech certification."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import re
import copy


class Tee:
    def __init__(self, stream, log): self.stream, self.log = stream, log
    def write(self, text):
        self.log.write(text); self.log.flush()
        return self.stream.write(text)
    def flush(self): self.stream.flush(); self.log.flush()


def begin(work):
    directory = Path(tempfile.mkdtemp(prefix='qa_', dir=work))
    log = (directory / 'render.log').open('x', encoding='utf-8')
    sys.stdout, sys.stderr = Tee(sys.stdout, log), Tee(sys.stderr, log)
    return directory


def dump(directory, name, data):
    with (Path(directory) / name).open('x', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def cut_coverage(edl, index, sentences):
    eligible, checked, missing, skipped = 0, 0, [], []
    for chapter in edl.get('chapters', []):
        for s in chapter.get('segments', []):
            if s.get('mode') != 'talk': continue
            eligible += 1
            source = s.get('src') or index.get(s.get('i'))
            if s.get('snap') is False:
                skipped.append(source)
            elif not source or not any(a < s['in'] + s['dur'] and b > s['in'] for a, b, _ in sentences(source)):
                missing.append(source)
            else: checked += 1
    return dict(eligible=eligible, checked=checked, missing_transcript=missing, skipped=skipped,
                status='PASS' if eligible and checked == eligible else 'NOT_CHECKED')


def fact(lines, got, segs, metadata):
    """Actual scheduled card times, retaining explicit source-relative evidence."""
    s = next((s for s in segs if s['start'] <= got[0] < s['start'] + s['dur']), None)
    start = s['in'] + got[0] - s['start'] if s else None
    return dict(source=s['fname'] if s else None, start=start,
                end=start + got[1] if start is not None else None,
                timeline_start=got[0], timeline_end=got[0] + got[1], zh='\n'.join(lines),
                said_at=metadata.get('said_at'), original_quote=metadata.get('original_quote'),
                info_at=metadata.get('info_at_source'))


def snapshot(directory, edl, segs, facts, sfx, flashes, ass, source_durations):
    shots, cuts = [], []
    for n, s in enumerate(segs):
        source_end = s['in'] + s['dur']
        shot = dict(s.get('plan', {}), source=s['fname'], start=s['in'], end=source_end,
                    timeline=s['start'], duration=s['dur'], mode=s['mode'], chapter=s['ch'])
        shots.append(shot)
        nxt = segs[n + 1] if n + 1 < len(segs) else None
        continuous = nxt and nxt['fname'] == s['fname'] and abs(nxt['in'] - source_end) < .5
        if s['mode'] == 'talk' and not continuous:
            duration = source_durations.get(s['fname'])
            cuts.append(dict(source=s['fname'], out=source_end, t=s['start'] + s['dur'],
                             clip_end=source_end >= duration - .2 if duration is not None else None,
                             source_duration=duration, source_tail_seconds=max(0, duration - source_end) if duration is not None else None,
                             planned_out=s['in'] + s.get('planned_dur', s['dur']),
                             removed_seconds=s.get('planned_dur', s['dur']) - s['dur']))
    dump(directory, 'timeline.json', shots)
    dump(directory, 'cuts.json', cuts)
    dump(directory, 'facts.json', facts)
    dump(directory, 'sfx_cues.json', [dict(t=t, file=f, gain=g, kind='effect', below_voice_db=None) for t, f, g in sfx])
    dump(directory, 'flashes.json', flashes)
    effective = copy.deepcopy(edl)
    for chapter in effective.get('chapters', []): chapter['segments'] = []
    for s in segs:
        segment = dict(s.get('plan', {}), **{'in': s['in'], 'dur': s['dur'], 'mode': s['mode']})
        effective['chapters'][s['ch']]['segments'].append(segment)
    dump(directory, 'edl.json', effective)
    shutil.copyfile(ass, Path(directory) / 'subs.ass')
    captions = []
    def seconds(text):
        h, m, s = text.split(':'); return int(h) * 3600 + int(m) * 60 + float(s)
    for line in Path(ass).read_text(encoding='utf-8-sig').splitlines():
        if not line.startswith('Dialogue:'): continue
        parts = line.split(',', 9)
        if len(parts) != 10 or parts[3] not in ('Talk', 'VO'): continue
        text = re.sub(r'\{[^}]*\}', '', parts[9]).replace('\\N', '\n')
        captions.append(dict(source='__timeline__', start=seconds(parts[1]), end=seconds(parts[2]), zh=text.split('\n')[0], style=parts[3]))
    dump(directory, 'captions.json', captions)
    transcript_path = edl.get('clip_subs')
    if transcript_path and Path(transcript_path).is_file():
        transcript = json.loads(Path(transcript_path).read_text(encoding='utf-8-sig'))
        words = {name: [w for seg in item.get('segs', []) if len(seg) > 3 for w in seg[3]]
                 for name, item in transcript.items() if isinstance(item, dict)}
        dump(directory, 'words.json', words)
    def srt_time(t):
        ms = round(t * 1000); sec, ms = divmod(ms, 1000); minute, sec = divmod(sec, 60); hour, minute = divmod(minute, 60)
        return f'{hour:02}:{minute:02}:{sec:02},{ms:03}'
    (Path(directory) / 'subs.srt').write_text('\n\n'.join(f'{i}\n{srt_time(c["start"])} --> {srt_time(c["end"])}\n{c["zh"]}' for i, c in enumerate(captions, 1)) + '\n', encoding='utf-8')
    extra = Path(ass).parent / 'layout_extra.json'
    if extra.is_file(): shutil.copyfile(extra, Path(directory) / extra.name)


def finish(directory, video, renderer, switches):
    path = Path(video)
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''): h.update(chunk)
    revision = subprocess.run(['git', '-C', str(Path(renderer).parent), 'rev-parse', 'HEAD'], capture_output=True, text=True)
    dump(directory, 'render_manifest.json', dict(video=str(path.resolve()), video_sha256=h.hexdigest(),
         renderer_sha256=hashlib.sha256(Path(renderer).read_bytes()).hexdigest(),
         skill_commit=revision.stdout.strip() if revision.returncode == 0 else None,
         effects=switches, complete=True,
         artifacts={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(directory).iterdir()
                    if p.suffix in ('.json', '.ass', '.srt')}))
