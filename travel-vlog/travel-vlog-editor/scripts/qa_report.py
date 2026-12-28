"""Run the existing QA checks and collect review evidence without rendering or fixing media.

Every row of the report ends as one of three outcomes (qa.md):
  BROKEN       the file is broken or the creator has complained about exactly this: fix before delivery. The only outcome that
               makes this script exit 1. A --video that is missing, unreadable by ffprobe or lacks a video or an audio
               stream is BROKEN; so is a land leg of the route map drawn across water (check_routes.py, row 24).
  NOTE         a check found something for the editor to read and judge; a departure gets one line in the delivery note.
  NOT_CHECKED  an input file or the data was missing, or a check could not run. Never a failure.
plus 人工抽查 (requires review outside the script) and PASS.

Sidecars default to the final ASS directory, never another version's work directory.
Source times and timeline times are kept distinct. A plan is not render evidence.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys

from check_speech import read_ass, kind
from check_pace import layout, to_timeline

SCRIPTS = Path(__file__).resolve().parent
BROKEN, NOTE, NOT_CHECKED, MANUAL, PASS = 'BROKEN', 'NOTE', 'NOT_CHECKED', '人工抽查', 'PASS'
ORDER = (BROKEN, NOTE, NOT_CHECKED, MANUAL, PASS)
RULES = {
    1: 'AUD-04', 2: 'AUD-05', 3: 'AUD-06', 4: 'PLACE-01/02', 5: 'CUT-03',
    6: 'SEL-01/02', 7: 'OPEN-01', 8: 'CUT-05', 9: 'AUD-07', 10: 'PLACE-03',
    11: 'OPEN-03/STORY-01/02', 12: 'REV-01', 13: 'SUB-01/02/03', 14: 'INFO-01',
    15: 'PLACE-04/05', 16: 'PLACE-06/07', 17: 'INFO-03/04/05/07',
    18: 'CUT-08/SUB-04/05/SEL-09', 19: 'CUT-09/10/TRN-04/REV-03/04/05',
    20: 'SUB-06/07/08', 21: 'REV-02', 22: 'SCN-01',
    23: 'SEL-06/07/08/11/12/SCN-04/CUT-06',
    24: 'TRN-03/05/SCN-02/03/INFO-02/08/STORY-03',
    25: 'OPEN-05/TALK-01/AUD-08/SCN-03/PACE-02', 26: 'AUD-02',
    27: 'CUT-07', 28: 'PACE-01/03', 29: 'AUD-10/响度/解码',
}
# Statuses that mean "the data to check was missing", whichever script reports them: not checked, never a failure.
UNCHECKED = {'note', 'not_certified', 'no_gps', 'no_words', 'no_onset', 'unmapped', 'ambiguous', 'no_info_at',
             'transition_check_empty', 'promise_unmarked', 'no_purpose', 'no_scene'}
SKIP = {'ok', 'picture_ok', 'clip_end'}
LUFS, LUFS_TOL, TRUE_PEAK, AV_DELTA = -16.0, 1.0, -1.0, 0.1   # the technical targets (audio.md): -16 LUFS +/- 1, true peak <= -1 dBTP
HEADER = ('结果分三种。**BROKEN（坏了）**：成片不在或读不了、缺视频流或音频流、文件解码出错、音画长度不一致、地图上陆路画到了海上、响度或真峰值超标、字幕越来越晚、画面元素的框相交、'
          '切点落在一句话或一个字中间、地名条和现有 GPS 或创作者说的地方矛盾；修好再交，只有它让本脚本返回 1。'
          '**NOTE（提醒）**：节奏、占比、标注、转场长短、卡片时机和间隔、重复用镜头、背景音高低、数量和基准对照；'
          '看了自己判断，没照做的在交付说明里写一句。**NOT_CHECKED（没查）**：缺输入文件或数据、检查没跑成；照实写没查，不算不合格。'
          '「人工抽查」指脚本之外另查的项；PASS 是自动检查跑完没发现问题。')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def stamp(t):
    if t is None: return '时间待定位'
    return f'{int(t // 60):02d}:{t % 60:05.2f}'


def cell(value):
    if value is None: return '—'
    if isinstance(value, (dict, list)): value = json.dumps(value, ensure_ascii=False)
    return str(value).replace('|', '\\|').replace('\n', '<br>')


def measured(value):
    """True for a usable measurement: a real, finite number. NaN compares False with every limit, so it would pass them all."""
    try: return type(value) in (int, float) and math.isfinite(value)
    except OverflowError: return False


def seconds(value):
    """An ffprobe duration as a number, or None when it is absent or unusable ('N/A', 'nan')."""
    try: t = float(value)
    except (TypeError, ValueError, OverflowError): return None
    return t if math.isfinite(t) else None


def table(headers, rows):
    return '\n'.join(['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |'] +
                     ['| ' + ' | '.join(cell(v) for v in row) + ' |' for row in rows])


def group_events(events, styles, staggered=False):
    """Merge the multiple ASS text lines belonging to one overlay, not nearby cards."""
    groups = {}
    for e in events:
        if not styles(e['style']): continue
        key = (round(e['start'], 2), round(e['end'], 2))
        groups.setdefault(key, []).append(e['text'])
    rows = [dict(start=a, end=b, text=' / '.join(dict.fromkeys(texts))) for (a, b), texts in sorted(groups.items())]
    if not staggered: return rows
    merged = []
    for row in rows:
        # ChapterSub fades in after Chapter but ends with the same title block.
        if merged and row['end'] == merged[-1]['end'] and row['start'] - merged[-1]['start'] < 1:
            merged[-1]['text'] += ' / ' + row['text']
        else: merged.append(row)
    return merged


def project_onsets(onsets, shots, index=None):
    """Project voice-stem source timestamps through actual rendered talk shots."""
    mapped, missing = [], []
    for s in shots:
        if s.get('mode') != 'talk' and s.get('purpose') != 'talk': continue
        source = str(s['source'])
        keys = [source, (index or {}).get(source)]
        values = next((onsets[k] for k in keys if k in onsets), None)
        if values is None:
            missing.append(source)
            continue
        mapped.extend(s['timeline'] + t - s['start'] for t in values if s['start'] <= t < s['end'])
    return dict(onsets, __timeline__=sorted(mapped)), sorted(set(missing))


# Reference ranges from pacing-benchmarks.md (five benchmark videos, three by one author): compared, never a pass mark.
PROFILE_BOUNDS = {'first_sustained_speech_s': (0, 20), 'own_voice_share': (.45, 1), 'vo_share': (0, .10),
                  'shot_len_p50': (5, 8), 'shot_len_p90': (15, 25), 'cuts_first_30s': (4, 6)}


def profile_notes(profile):
    """Row 25: (state, message) notes for one pace_profile result. Outside the reference range is a NOTE."""
    notes = []
    for k, (lo, hi) in PROFILE_BOUNDS.items():
        value = profile.get(k)
        if value is None: notes.append((NOT_CHECKED, f'pace_profile 缺 {k}'))
        elif not lo <= value <= hi: notes.append((NOTE, f'{k}={value}（参考 {lo}–{hi}，对照 pacing-benchmarks.md，不是及格线）'))
        else: notes.append((PASS, f'{k}={value}（参考 {lo}–{hi}）'))
    own, vo = profile.get('own_voice_share'), profile.get('vo_share')
    if own is not None and vo is not None and own + vo and vo > (own + vo) / 4:
        notes.append((NOTE, f'AI 旁白占全部说话 {vo / (own + vo):.1%}：看一下是否盖过了创作者自己的声音'))
    return notes


def technical_notes(durations, lufs=None, peak=None, decode_rc=None, decode_errors=()):
    """Row 29: the finished file itself. durations = {'audio': s, 'video': s}; lufs / peak from ebur128 on the
    encoded audio; decode_rc / decode_errors from a full decode (None = not run).
    A value that is not a usable measurement is NOT_CHECKED, never PASS."""
    notes = []
    if set(durations) != {'audio', 'video'}: notes.append((NOT_CHECKED, f'ffprobe 缺音频或视频流时长: {durations}'))
    elif not all(measured(t) and t >= 0 for t in durations.values()):
        notes.append((NOT_CHECKED, f'AUD-10 音频或视频流时长不是有效数值，没比音画长度: {durations}'))
    else:
        delta = abs(durations['video'] - durations['audio'])
        if delta <= AV_DELTA and not all(durations.values()):   # two empty streams agree, but nothing was compared
            notes.append((NOT_CHECKED, f'AUD-10 流时长为 0，没比音画长度: {durations}'))
        else: notes.append((BROKEN if delta > AV_DELTA else PASS, f'AUD-10 音画时长差 {delta:.3f} s（容差 {AV_DELTA} s）: {durations}'))
    if decode_rc is None: notes.append((NOT_CHECKED, '没做完整解码，没测响度和真峰值'))
    else:
        if decode_rc or decode_errors:
            notes.append((BROKEN, f'完整解码出错（退出码 {decode_rc}）: ' + ' / '.join(list(decode_errors)[:3])))
        else: notes.append((PASS, '完整解码无错误'))
        if lufs is None and peak is None: notes.append((NOT_CHECKED, 'ebur128 没给出响度/真峰值（没有音轨？）'))
        else:
            # judged one by one: an unusable value must not hide a real fault in the other
            if not measured(lufs): notes.append((NOT_CHECKED, f'响度读数无效，没查: {lufs}'))
            else: notes.append((BROKEN if abs(lufs - LUFS) > LUFS_TOL else PASS, f'响度 {lufs} LUFS（目标 {LUFS} ± {LUFS_TOL}）'))
            if not measured(peak): notes.append((NOT_CHECKED, f'真峰值读数无效，没查: {peak}'))
            else: notes.append((BROKEN if peak > TRUE_PEAK else PASS, f'真峰值 {peak} dBTP（上限 {TRUE_PEAK}；超了用 tp_fix.py 只重做音频）'))
    return notes


def classify(name, f, nums):
    """(state, rows) of one finding of a check script, or None for a clean row."""
    status = f.get('status', f.get('kind', 'finding'))
    target = nums
    if name == 'check_speech':
        target = [16] if status == 'place_said_elsewhere' else [18] if status in ('voice_at_cut', 'no_words', 'clip_end') else [17]
        if status == 'note': target = [16] if 'places.json' in f.get('text', '') else [18]
    elif name == 'check_timing': target = [14] if f.get('kind') == 'card' else [13]
    if status in SKIP: return None
    if status in UNCHECKED: return NOT_CHECKED, target
    if name == 'check_overlap' or status in ('too_far', 'place_said_elsewhere', 'drift') or (
            name == 'check_speech' and status == 'voice_at_cut' and f.get('inside_word')):
        return BROKEN, target
    return NOTE, target


class Report:
    def __init__(self, args):
        self.a = args
        self.notes = {n: [] for n in RULES}
        self.broken, self.timed = [], []
        self.runs = {}
        self.sections = []
        self.inputs = {}
        self.evidence = args.output.with_suffix('.evidence')
        self.evidence.mkdir(parents=True, exist_ok=False)
        self.edl = self.get('edl', args.edl, {}, list(RULES))
        try: self.shots = layout(self.edl) if self.edl else []
        except (ValueError, TypeError, KeyError) as e:
            self.shots = []
            self.note(list(RULES), NOT_CHECKED, f'EDL 结构无法读取: {e}')
        self.duration = max((s['t_end'] for s in self.shots), default=0)
        self.events = []
        if self.require(args.ass, 'subs.ass', list(RULES)):
            try: self.events = read_ass(args.ass)
            except (ValueError, OSError) as e: self.note(list(RULES), NOT_CHECKED, f'ASS 无法读取: {e}')
        if not self.events: self.note([4, 13, 16, 17, 20, 24, 25], NOT_CHECKED, 'ASS 没有可检查事件')
        if not self.require(args.video, '成片视频', [20, 25, 26]):   # the film to check is not there: BROKEN, never a silent exit 0
            self.note([29], BROKEN, f'要查的成片不在: {args.video}')
        self.manifest_effects = set()
        self.cards = group_events(self.events, lambda s: kind(s) == 'card')

    def note(self, nums, state, message, t=None):
        for n in nums: self.notes[n].append((state, message))
        rule = '/'.join(RULES[n] for n in nums)
        if state == BROKEN: self.broken.append((t, rule, message))
        elif state == NOTE: self.timed.append((t, rule, message))

    def require(self, path, label, nums):
        if path and Path(path).is_file():
            self.inputs[label] = str(Path(path).resolve())
            return True
        self.note(nums, NOT_CHECKED, f'缺输入 {label}: {path or "未指定"}')
        return False

    def get(self, name, path, default, nums):
        if not self.require(path, name, nums): return default
        try:
            data = read_json(path)
            if not isinstance(data, type(default)):
                raise ValueError(f'expected {type(default).__name__}, got {type(data).__name__}')
            return data
        except (OSError, ValueError) as e:
            self.note(nums, NOT_CHECKED, f'{name} 无法解析: {e}')
            return default

    def sidecar(self, name):
        return self.a.ass.parent / name

    def time_of(self, f):
        if f.get('source') == '__timeline__': return f.get('start')
        for k in ('t', 't_start', 'timeline'):
            if isinstance(f.get(k), (int, float)): return f[k]
        if 'minute' in f: return float(f['minute']) * 60
        where = str(f.get('where', f.get('second', '')))
        shot = next((s for s in self.shots if s['where'] == where), None)
        if shot: return shot['timeline']
        ch = f.get('chapter')
        if ch is not None:
            shot = next((s for s in self.shots if s['where'].startswith(f'chapter {ch} ') and str(s.get('i')) == str(f.get('clip'))), None)
            if shot: return shot['t_end']
        if 'source' in f and isinstance(f.get('start'), (int, float)):
            shot = next((s for s in self.shots if str(s.get('source')) == str(f['source']) and s.get('start', 0) <= f['start'] <= s.get('end', 0)), None)
            if shot: return shot['timeline'] + f['start'] - shot['start']
        return None

    def run(self, name, nums, args, needs=(), file_json=False):
        missing = [str(p) for p in needs if not p or not Path(p).is_file()]
        if missing:
            for path in missing: self.note(nums, NOT_CHECKED, f'{name}: 缺输入 {path}')
            self.runs[name] = dict(state=NOT_CHECKED, detail='缺输入: ' + ', '.join(missing))
            return None
        out = self.evidence / (name + '.json')
        cmd = [sys.executable, '-X', 'utf8', str(SCRIPTS / (name + '.py')), *map(str, args), '--json']
        if file_json: cmd.append(str(out))
        try:
            p = subprocess.run(cmd, cwd=self.evidence, capture_output=True, text=True,
                               encoding='utf-8', errors='replace', timeout=self.a.timeout)
            if p.returncode not in (0, 1): raise ValueError(f'exit {p.returncode}: {p.stderr[-1600:]}')
            data = read_json(out) if file_json and out.is_file() else json.loads(p.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            detail = str(e)
            if 'p' in locals(): detail += '\n' + p.stderr[-1600:]
            self.note(nums, NOT_CHECKED, f'{name} 没跑成: {detail}')
            self.runs[name] = dict(state=NOT_CHECKED, command=cmd, detail=detail)
            return None
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        findings = data if isinstance(data, list) else next((data[k] for k in ('findings', 'problems', 'reuse', 'collisions', 'labels', 'rows') if k in data), [])
        states, unchecked = [], Counter()
        for f in findings:
            got = classify(name, f, nums)
            if got is None: continue
            state, target = got
            states.append(state)
            if state == NOT_CHECKED:   # missing tags or data: one line per kind, not one per shot
                key = (f.get('status', f.get('kind', 'finding')), tuple(target))
                if not unchecked[key]: self.note(target, NOT_CHECKED, f'{name}: {key[0]}（例：{cell(f)}）')
                unchecked[key] += 1
            else: self.note(target, state, f'{name}: {cell(f)}', self.time_of(f))
        for (status, target), count in unchecked.items():
            if count > 1: self.note(list(target), NOT_CHECKED, f'{name}: {status} 共 {count} 处')
        if isinstance(data, dict) and (data.get('shots') == 0 or data.get('checked') == 0 or data.get('events') == 0):
            states.append(NOT_CHECKED); self.note(nums, NOT_CHECKED, f'{name}: 检查对象为空')
        if name == 'bed_gap':
            gap, floor = data.get('bed_gap_db'), data.get('min_gap_db', 8)
            if data.get('insufficient') or not measured(gap):
                states.append(NOT_CHECKED); self.note(nums, NOT_CHECKED, 'bed_gap: 可比较的声音窗口不足')
            elif gap < floor:
                states.append(NOTE); self.note(nums, NOTE, f'bed_gap_db={gap} 低于默认 {floor} dB：听一下无人声段是否太响、有没有盖住创作者的声音')
        self.note(nums, PASS, f'{name} 跑完，完整结果见证据 JSON')
        self.runs[name] = dict(state=next((s for s in ORDER if s in states), PASS), command=cmd, result=data)
        return data

    def section(self, title, headers, rows):
        self.sections.append('## ' + title + '\n\n' + table(headers, rows or [['—'] + ['无记录或缺输入'] * (len(headers) - 1)]))

    def provenance(self):
        """Row 21: do the report's sidecars and video belong to the same render? A mismatch is a note, not a failure."""
        a = self.a
        manifest = self.sidecar('render_manifest.json')
        if not manifest.is_file():
            self.note([21], NOT_CHECKED, '没有 render_manifest.json：没核对成片和这些证据文件是不是同一次渲染')
            return {}
        data = self.get('render_manifest.json', manifest, {}, [21])
        if not data.get('complete'): self.note([21], NOTE, '渲染清单没有完成标记（渲染可能中断过）')
        for name, expected in data.get('artifacts', {}).items():
            path = self.sidecar(name)
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                self.note([21], NOTE, f'证据文件和渲染清单对不上: {name}')
        if a.video.is_file() and data.get('video_sha256'):
            h = hashlib.sha256()
            with a.video.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''): h.update(chunk)
            if h.hexdigest() != data['video_sha256']: self.note([21], NOTE, '成片 SHA-256 和渲染清单不符：查的可能不是这次渲染的文件')
            else: self.note([21], PASS, '成片和渲染清单是同一个文件')
        effects = data.get('effects') or {}
        self.manifest_effects = set(effects)   # what the manifest records is not repeated from render.log
        for leg in effects.get('trn05_plain_legs') or []:
            self.note([24], NOTE, f'TRN-05 交通工具没写清，画成了没有车辆图标的线: {cell(leg)}（交付说明里写一句）')
        for w in effects.get('cut_ok') or []:
            self.note([5], NOTE, f'CUT-03 有理由放行的切点: {cell(w)}（交付说明里写一句）', None)
        return data

    def routes(self):
        """Row 24: map legs by land that are drawn across water (check_routes.py; 「你总不可能是海上飘过去的吧」).
        A land leg over water is a factual error on screen: BROKEN. Missing stop tables or land data: NOT_CHECKED."""
        m = self.edl.get('map') or {}
        if len(m.get('route') or []) < 2:
            self.note([24], PASS, 'check_routes: EDL 没有画路线图，不用查')
            return
        try:
            import check_routes   # imports project_renderer/route_map.py (stop tables from the project's map_tables.json)
            rm = check_routes.route_map
            rm.configure(self.edl)   # the renderer merges the EDL's own map_ll / map_via the same way
            unknown = [f'{a} -> {b}' for a, b, mode in check_routes.legs(self.edl)
                       if mode not in ('ferry', 'flight') and (a not in rm.LL or b not in rm.LL)]
            if unknown: self.note([24], NOT_CHECKED, 'check_routes: 站点坐标表里没有这些段的站，没查是否画到海上: ' + '; '.join(unknown))
            if not rm.land(): raise ValueError('陆地数据是空的')
            bad = check_routes.check(str(self.a.edl))
            chords = check_routes.straight(str(self.a.edl))
        except (ImportError, OSError, ValueError, KeyError, TypeError) as e:
            self.note([24], NOT_CHECKED, f'check_routes 没跑成（缺地图站点表或陆地数据？）: {type(e).__name__}: {e}')
            self.runs['check_routes'] = dict(state=NOT_CHECKED, detail=str(e))
            return
        for a, b, mode, wet in bad:
            self.note([24], BROKEN, f'check_routes: {a} -> {b}（{mode}）画出的线 {wet}% 在海上；陆路要沿实际线路走（route_map via 补中间站）')
        if not bad: self.note([24], PASS, 'check_routes: 陆路段没有画到海上')
        for a, b, mode, km in chords:   # INFO-05: a long leg without waypoints is a ruler-straight line on the map
            self.note([24], NOTE, f'check_routes: {a} -> {b}（{mode}）约 {km} km，没有中间点，画出来是一条直线；按实际线路补走向（map_via），线路本来就直的在交付说明里说一句')
        self.runs['check_routes'] = dict(state=BROKEN if bad else PASS, result=[list(x) for x in bad])

    def media(self):
        """Row 29: decode the whole file, measure loudness / true peak on the encoded audio, compare stream lengths."""
        v = self.a.video
        if not v.is_file(): return   # already BROKEN on row 29 (__init__)
        durations = {}
        try:
            pr = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(v)],
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:   # the tool itself is missing or hung: the file was not looked at
            self.note([29], NOT_CHECKED, f'ffprobe 没跑成: {e}')
            return
        try:
            if pr.returncode: raise ValueError(f'exit {pr.returncode}: {pr.stderr.strip()[-300:]}')
            media = json.loads(pr.stdout)
            streams = media['streams']
        except (ValueError, KeyError, TypeError) as e:   # a file ffprobe cannot read is a broken file
            self.note([29], BROKEN, f'ffprobe 读不了这个文件（文件坏了或不是视频）: {e}')
            return
        missing = [zh for k, zh in (('video', '视频流'), ('audio', '音频流')) if not any(s.get('codec_type') == k for s in streams)]
        if missing:
            self.note([29], BROKEN, '成片缺' + '、'.join(missing))
            return
        durations = {s['codec_type']: seconds(s.get('duration')) for s in streams
                     if s.get('codec_type') in ('audio', 'video') and seconds(s.get('duration')) is not None}
        self.duration = max(seconds((media.get('format') or {}).get('duration')) or 0, *durations.values(), self.duration)
        rc, errors, lufs, peak = None, [], None, None
        if not self.a.skip_decode:
            try:
                p = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-xerror', '-i', str(v), '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                                   capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=max(self.a.timeout, 1800))
                rc, log = p.returncode, p.stderr
                # "Input #0, ..., from '<path>':" repeats the file name, which may itself contain one of these words
                errors = [line.strip() for line in log.splitlines()
                          if not line.startswith('Input #') and re.search(r'error|corrupt|invalid data', line, re.I)]
                # A progress line is not the final integrated measurement.
                stats = log.rsplit('Summary:', 1)[-1].rsplit('Integrated loudness:', 1)[-1]
                def reading(label, unit):
                    values = re.findall(rf'(?m)^\s*{label}:\s*(\S+)\s+{unit}\b', stats)
                    if not values: return None
                    try: return float(values[-1])
                    except (ValueError, OverflowError): return None
                lufs, peak = reading('I', 'LUFS'), reading('Peak', 'dBFS')
            except (OSError, subprocess.TimeoutExpired) as e:
                self.note([29], NOT_CHECKED, f'完整解码没跑成: {e}')
                rc, errors = None, []
        else: self.note([29], NOT_CHECKED, '--skip-decode：按要求跳过了完整解码')
        for state, message in technical_notes(durations, lufs, peak, rc, errors):
            self.note([29], state, message)

    def execute(self):
        a = self.a
        self.provenance()
        facts = self.get('facts.json', a.facts, [], [10, 14, 17, 24])
        words = self.get('words.json', a.words, {}, [8, 18])
        places = self.get('places.json', a.places, {}, [4, 15, 16])
        caps = self.get('captions.json', a.captions, [], [13, 24])
        if not caps: self.note([13, 24], NOT_CHECKED, 'captions.json 没有字幕记录')
        if self.cards and not facts: self.note([14, 17, 24], NOT_CHECKED, 'ASS 有卡片但 facts.json 没有对应记录')
        cuts_path = a.cuts or self.sidecar('cuts.json')
        cuts = self.get('cuts.json', cuts_path, [], [5, 8, 18])
        onsets = a.onsets or self.sidecar('onsets.json')
        index = Path(self.edl.get('index_csv', str(self.sidecar('index.csv'))))
        coords = a.coords or Path(self.edl.get('coords_csv', str(self.sidecar('coords.csv'))))
        self.run('check_reuse', [6], [a.edl], [a.edl])
        self.run('check_purpose', [23], [a.edl], [a.edl])
        speech_args = [a.ass]
        if a.places and a.places.is_file(): speech_args += ['--places', a.places]
        if cuts_path.is_file() and a.words and a.words.is_file(): speech_args += ['--cuts', cuts_path, '--words', a.words]
        speech = self.run('check_speech', [16, 17, 18], speech_args, [a.ass])
        timing_args = [a.captions] if a.captions else []
        if onsets.is_file():
            onset_data = self.get('onsets.json', onsets, {}, [13])
            if any(c.get('source') == '__timeline__' for c in caps) and '__timeline__' not in onset_data:
                actual = a.timeline or self.sidecar('timeline.json')
                if self.require(actual, 'timeline.json for onset projection', [13]):
                    actual_shots = layout(read_json(actual))
                    aliases = {}
                    if index.is_file():
                        aliases = dict(line.split(',', 1) for line in index.read_text(encoding='utf-8-sig').splitlines() if ',' in line)
                    mapped, missing = project_onsets(onset_data, actual_shots, aliases)
                    if missing: self.note([13], NOT_CHECKED, '缺来源人声起点: ' + ', '.join(missing))
                    onsets = self.evidence / 'onsets.timeline.json'
                    onsets.write_text(json.dumps(mapped, ensure_ascii=False), encoding='utf-8')
                else: self.note([13], NOT_CHECKED, '源片 onsets 无法投影到成片字幕，未假定原始 EDL 就是实际时间线')
            timing_args += ['--onsets', onsets]
        else: self.note([13], NOT_CHECKED, f'缺输入 onsets.json: {onsets}（只查了字幕长度，没查和人声对齐）')
        if a.facts and a.facts.is_file(): timing_args += ['--facts', a.facts]
        self.run('check_timing', [13, 14], timing_args, [a.captions])
        self.run('check_place_gps', [4, 15], [a.edl, index, coords, a.places], [a.edl, index, coords, a.places])
        self.run('check_overlap', [24], [a.ass], [a.ass])
        pace_args = [a.edl]
        if a.captions and a.captions.is_file(): pace_args += ['--captions', a.captions]
        if a.facts and a.facts.is_file(): pace_args += ['--facts', a.facts]
        self.run('check_pace', [24], pace_args, [a.edl])
        self.routes()
        vad = self.run('check_vad', [19], [a.edl], [a.edl, index])  # Never --fix.
        self.run('check_sync', [20], [a.video, a.ass], [a.video, a.ass])
        timeline = a.timeline or self.sidecar('timeline.json')
        srt = a.srt or self.sidecar('subs.srt')
        profile = self.run('pace_profile', [25], [a.video, '--shots', timeline, '--ass', a.ass, '--srt', srt, '--cards', len(self.cards)],
                           [a.video, a.ass, timeline, srt], file_json=True)
        if profile:
            for state, message in profile_notes(profile): self.note([25], state, message)
            states = {s for s, _ in self.notes[25]}
            self.runs['pace_profile']['state'] = next((s for s in ORDER if s in states), PASS)
        self.run('bed_gap', [26], [a.video, '--ass', a.ass], [a.video, a.ass])
        self.media()
        self.auto_tables(facts, words, cuts, places, speech, vad)
        self.manual_checks()

    def auto_tables(self, facts, words, cuts, places, speech, vad):
        rows = []
        # Compiled facts carry explicit timeline_* values; older facts remain source-relative.
        mapped = []
        for f in facts:
            if 'timeline_start' in f:
                mapped.append(dict(f, start=f['timeline_start'], end=f['timeline_end']))
            else: mapped.extend(to_timeline([f], self.shots))
        no_said = []
        for c in self.cards:
            f = next((f for f in mapped if abs(f['start'] - c['start']) < .11 and str(f.get('zh', '')).split('\n')[0] in c['text']), {})
            said = f.get('said_at')
            quote = f.get('original_quote')
            if quote is None and said is not None:
                ws = words.get(str(f.get('source')), [])
                quote = ''.join(str(w[2]) for w in ws if w[0] <= said <= w[1]) or None
            rows.append([stamp(c['start']), round(c['end'] - c['start'], 2), c['text'], said, quote])
            if said is None or not quote: no_said.append(stamp(c['start']))
        if no_said: self.note([17], NOT_CHECKED, f'{len(no_said)} 张卡片没有 said_at/对应原话，没查卡片是否等创作者说到再出: ' + ', '.join(no_said[:8]))
        self.section('卡片（said_at 为来源片段时间；起点为成片时间）', ['起点', '时长 s', '文字', 'said_at', '对应原话'], rows)
        rows = []
        for c in cuts:
            ws = words.get(str(c['source']))
            before = [w[1] for w in (ws or []) if w[1] <= c['out']]
            after = [w for w in (ws or []) if w[0] < c['out'] + 1.5 and w[1] > c['out']]
            rows.append([stamp(c.get('t')), c['source'], c['out'], round(c['out'] - max(before), 3) if before else None,
                         bool(after) if ws is not None else None, c.get('clip_end'), c.get('planned_out'), c.get('removed_seconds')])
        self.section('切口（原话逐字时间，不冒充声学检测）', ['成片出点', '来源', '来源出点 s', '距最后字 s', '后 1.5 s 有词', 'clip_end', '计划出点', '剪掉 s'], rows)
        if cuts:
            self.section('切口后舍弃的源片尾部', ['成片出点', '源片总长 s', '源片出点 s', '舍弃尾部 s'],
                         [[stamp(c.get('t')), c.get('source_duration'), c['out'], c.get('source_tail_seconds')] for c in cuts])
        if any(s.get('mode') == 'talk' for s in self.shots) and not cuts:
            self.note([8, 18], NOT_CHECKED, 'EDL 有 talk，但 cuts.json 没有切口记录')
        if vad:
            self.section('VAD 声学切口清单（只是要回听的地方，不是判定）', ['章节', '片段', '入点', '出点', '跨入点人声', '出点附近人声', 'clip_end', '状态'],
                         [[r['chapter'], r['clip'], r['start'], r['out'], r['in_speech'], r['out_speech'], r['clip_end'], r['status']] for r in vad['rows']])
        gps = self.runs.get('check_place_gps', {}).get('result', {}).get('labels', [])
        self.section('地名条', ['文字', '出现', '时长 s', 'GPS 核对', '说话核对'],
                     [[e['text'], stamp(e['start']), round(e['end'] - e['start'], 2),
                       [r for r in gps if r['place'] in e['text']] or None,
                       [r for r in (speech or []) if r.get('status') == 'place_said_elsewhere' and abs(r.get('t', -99) - e['start']) < 1] or ('未检出冲突' if places and speech is not None else None)]
                      for e in group_events(self.events, lambda s: kind(s) == 'place')])
        for title, predicate in [('进度条', lambda s: s.lower() == 'route'), ('章节标题', lambda s: s in ('Chapter', 'ChapterSub', 'Big'))]:
            es = group_events(self.events, predicate, staggered=title == '章节标题')
            self.section(f'{title}（{len(es)} 个；ASS 实际事件；不限次数）', ['位置', '时长 s', '文字'],
                         [[stamp(e['start']), round(e['end'] - e['start'], 2), e['text']] for e in es])
        route, modes = self.edl.get('route', []), self.edl.get('route_modes', [])
        self.section('交通段', ['段', '出发', '到达', '种类', '证据截图/来源'],
                     [[i + 1, route[i], route[i + 1], modes[i] if i < len(modes) else None,
                       (self.edl.get('route_evidence') or {}).get(str(i + 1))] for i in range(max(0, len(route) - 1))])
        flashes = self.get('flashes.json', self.sidecar('flashes.json'), [], [19])
        self.section('闪白（实际渲染清单）', ['时刻', '前一个地方', '后一个地方'],
                     [[stamp(f.get('t')), f.get('from_place'), f.get('to_place')] for f in flashes])
        sfx_path = self.sidecar('sfx_cues.json')
        sfx = self.get('sfx_cues.json', sfx_path, [], [3]) if sfx_path.is_file() else []
        if not sfx_path.is_file(): self.note([3], NOT_CHECKED, '没有 sfx_cues.json：没查音效是否盖住人声')
        counts = Counter(int(f['t'] // 60) for f in sfx if f.get('kind') != 'ambience')
        self.section('音效每分钟（记录，不设上限；音量增益不等于实测峰值）', ['分钟', '条数', '明细'],
                     [[m, counts[m], [f for f in sfx if int(f['t'] // 60) == m]] for m in range(math.ceil(self.duration / 60))] if sfx else [])
        unmeasured = [f for f in sfx if f.get('below_voice_db') is None]
        if unmeasured: self.note([3], NOT_CHECKED, f'{len(unmeasured)} 条音效没有实测峰值，没查是否盖住人声；听一遍')
        for f in sfx:
            if f.get('below_voice_db') is not None and f['below_voice_db'] < 10:
                self.note([3], NOTE, f'音效 {stamp(f["t"])} 只比人声低 {f["below_voice_db"]} dB（默认 10 dB）：听一下是否盖住创作者的话', f['t'])
        if self.require(self.a.render_log, 'render.log', [5]):
            lines = Path(self.a.render_log).read_text(encoding='utf-8-sig', errors='replace').splitlines()
            short = [[i + 1, line] for i, line in enumerate(lines) if 'segment shorter than planned' in line]
            self.section('渲染日志：segment shorter than planned', ['日志行', '原文'], short or [['—', '日志中没有该记录']])
            if any('CUT-03' in line and 'PASS' in line for line in lines): self.note([5], PASS, '渲染日志：CUT-03 检查跑过')
            else: self.note([5], NOT_CHECKED, '日志里没有 CUT-03 检查的记录，不能从没报错推定它跑过')
            # Waived cuts and plain legs are listed once: from the manifest when it records them, else from the log.
            known = getattr(self, 'manifest_effects', set())
            for line in lines:
                if 'CUT-03 waived' in line and 'cut_ok' not in known: self.note([5], NOTE, '渲染日志: ' + line.strip())
                if line.startswith('NOTE TRN-05') and 'trn05_plain_legs' not in known: self.note([24], NOTE, '渲染日志: ' + line.strip())

    def manual_checks(self):
        benchmarks = self.sidecar('benchmarks')
        if benchmarks.is_dir():
            self.section('项目基准来源文件', ['文件', '核对'], [[p.name, '来源 URL / 用途待人工确认'] for p in benchmarks.iterdir() if p.is_file()])
        manual = {
            1: '按语音听审回听识别不出或很嘈杂的说话段', 2: '换了配乐的话，听换曲点', 4: '看地名条首帧是不是到了那个地方',
            5: '复听疑似半句的切口', 6: '核对开头一分钟里有没有同一个画面出现两次（开头用过、后面再出现的不算）', 7: '核对冷开场原话',
            8: '切到新场景前创作者的话说完了、留了一口气', 9: '听旁白下的环境声', 10: '核对到达镜头和讲到地点的旁白',
            11: '核对创作者说到的东西有讲解、插图对得上', 12: '对照上一版和创作者的修改意见', 13: '核对专名、外来词和拿不准的句子',
            14: '确认卡片讲的东西已经出现在画面里', 15: '核对用画面作证的地名条', 16: '核对地名和当地拼写的来源',
            17: '核对口误更正卡、创作者问的问题有答案', 18: '复听超过 2 s 没字幕的人声',
            19: '后半段抽 10 句看字幕和声音、看闪白只在换地方时出现', 20: '拿不准的句子回听',
            22: '每场有没有看点、创作者的评价是否保留', 23: '看镜头有没有无聊的停留',
            24: '看转场时叠加的元素、地名条停留够读完', 25: '和基准对照看节奏，回看长时间没有创作者的段落',
            27: '成片里有没有渲染器做不了的软转场', 28: '基准来源和用途',
        }
        samples = sorted({round(self.duration * p, 2) for p in (.1, .3, .5, .7, .9)})
        self.section('人工抽查时间点（供复看、复听）', ['行', '要看什么', '时间点'],
                     [[n, reason, ', '.join(stamp(t) for t in samples)] for n, reason in manual.items()])
        for n, reason in manual.items(): self.note([n], MANUAL, reason + '；时间点见抽查表')
        scene_rows = []
        for i, ch in enumerate(self.edl.get('chapters', [])):
            scene_rows.append([i, ch.get('title'), ch.get('question'),
                               ch.get('one_liner', ch.get('finding', ch.get('number'))),
                               ch.get('verdict'), ch.get('promise'), ch.get('reason', '')])
        self.section('场景信息（EDL 里有就列出，没有不算缺）', ['章节', '标题', '观众问题', '收获/数字', '评价', 'promise', '保留理由'], scene_rows)
        for name in ('check_purpose', 'check_pace', 'check_sync', 'pace_profile'):
            data = self.runs.get(name, {}).get('result')
            if data is not None:
                self.sections.append('## ' + name + ' 完整结构化结果\n\n```json\n' + json.dumps(data, ensure_ascii=False, indent=2) + '\n```')
        exact = []
        for e in group_events(self.events, lambda s: s in ('Route', 'Place', 'PlaceJP', 'Chapter', 'ChapterSub', 'Card')):
            exact.append([stamp(e['start']), e['text'], '首帧/卡片 contact sheet'])
        second_half = [e for e in self.events if e['style'] == 'Talk' and e['start'] >= self.duration / 2]
        for i in range(min(10, len(second_half))):
            e = second_half[min(len(second_half) - 1, int(i * len(second_half) / 10))]
            exact.append([stamp(e['start']), e['text'], '后半程人声与字幕'])
        self.section('逐事件人工抽查点', ['时间', '内容', '检查'], exact)
        declared = [s for s in self.shots if s.get('audio_lead') or s.get('xfade')]
        if declared: self.note([27], NOTE, f'EDL 声明了 {len(declared)} 处 audio_lead/xfade：渲染器只做硬切，要在剪映里做，交付说明写明')
        for n in RULES:
            if not self.notes[n]: self.note([n], NOT_CHECKED, '没有自动检查，也没有输入')

    def state(self, n):
        states = {s for s, _ in self.notes[n]}
        return next((s for s in ORDER if s in states), NOT_CHECKED)

    def write(self):
        counts = Counter(self.state(n) for n in RULES)
        result = 1 if counts[BROKEN] else 0
        text = (f'**退出码 {result}。退出码 0 只表示「查了的项里没发现坏了的」，不表示「全都查过了」。'
                f'本次有 {counts[NOT_CHECKED]} 行没查（NOT_CHECKED），{counts[MANUAL]} 行待复核（人工抽查）。**\n\n')
        text += (f'QA 总结：{counts[BROKEN]} 行坏了（BROKEN），{counts[NOTE]} 行有提醒（NOTE），{counts[NOT_CHECKED]} 行没查（NOT_CHECKED），'
                f'{counts[MANUAL]} 行只剩人工抽查，{counts[PASS]} 行 PASS；共 {len(RULES)} 行，退出码 {result}。'
                '同一行里有几种结果时，按 BROKEN > NOTE > NOT_CHECKED > 人工抽查 > PASS 显示最重的一种。\n\n')
        text += HEADER + '\n\n'
        text += ('## 语音听审记录模板\n\n'
                 'Astra 独立实听或人工实听当前成片，任选其一。另记成片 SHA-256、音轨来源、实听方和覆盖时码。'
                 '每个有效人声段填一张表，每项填 1–5 的整数，按评分乘权重再除以 5 求和。'
                 '同一现象只扣一次。默认语气平实自然就给 5 分。\n\n'
                 '按有效人声片段时长加权，未取整总分达到 80 且无明确硬伤可通过。'
                 '实听确认错读或断词截字影响理解，即使高分也要局部修复并复听。'
                 '缺证据先补听。详见 references/qa.md「语音听审」。脚本不判听感。\n\n')
        speech = [('停顿', 35, '意群和句末换气是否顺畅'), ('读音', 30, '轻声、多音字、专名'),
                  ('语调', 15, '重音、升降和句尾'), ('像真人说话', 10, '整句连贯'),
                  ('语气', 5, '默认平实即可'), ('反 AI 感', 5, '机械重复或拼接感')]
        text += table(['项目', '评分', '权重', '听什么', '时码、原词与依据'],
                      [[item, '未验证', str(weight), cue, ''] for item, weight, cue in speech]) + '\n\n'
        text += '片段时长与得分 ___　加权总分 ___　待补听或局部复听 ___　听审结论 未验证\n\n'
        text += '只读检查；没有渲染，也没有修改视频。计划时间不等于成片时间。\n\n'
        order = lambda r: float('inf') if r[0] is None else r[0]
        text += '## 坏了（BROKEN，按时间）\n\n' + ('\n'.join(f'- {stamp(t)} · {rule} · {message}' for t, rule, message in sorted(self.broken, key=order)) or '没有检出；没查的行见下表。') + '\n\n'
        text += '## 提醒（NOTE，按时间）\n\n' + ('\n'.join(f'- {stamp(t)} · {rule} · {message}' for t, rule, message in sorted(self.timed, key=order)) or '没有。') + '\n\n'
        text += table(['行', '规则', '结果', '证据/缺项'], [[n, RULES[n], self.state(n), '<br>'.join(f'{s}: {m}' for s, m in self.notes[n])] for n in RULES]) + '\n\n'
        text += '## 自动脚本执行记录\n\n' + table(['脚本', '结果', '详情'], [[k, v['state'], v.get('detail', k + '.json（见证据目录）')] for k, v in self.runs.items()]) + '\n\n'
        text += '\n\n'.join(self.sections) + '\n\n## 输入文件\n\n' + table(['输入', '路径'], self.inputs.items()) + '\n'
        self.a.output.write_text(text, encoding='utf-8')
        (self.evidence / 'execution.json').write_text(json.dumps(self.runs, ensure_ascii=False, indent=2), encoding='utf-8')
        return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('edl', type=Path)
    p.add_argument('--ass', required=True, type=Path)
    p.add_argument('--video', required=True, type=Path)
    for name in ('facts', 'words', 'places', 'captions', 'render-log', 'cuts', 'onsets', 'coords', 'timeline', 'srt'):
        p.add_argument('--' + name, type=Path)
    p.add_argument('-o', '--output', required=True, type=Path)
    p.add_argument('--skip-decode', action='store_true', help='skip the full decode and loudness / true-peak measurement (row 29 then NOT_CHECKED)')
    p.add_argument('--legacy', action='store_true', help='no effect: planning files are optional, so an old episode needs no exemption')
    p.add_argument('--timeout', type=float, default=600, help='per-check timeout; a timed-out check is NOT_CHECKED')
    a = p.parse_args(argv)
    for k, value in vars(a).items():
        if isinstance(value, Path): setattr(a, k, value.resolve())
    for name in ('facts', 'words', 'places', 'captions'):
        if getattr(a, name) is None: setattr(a, name, a.ass.parent / (name + '.json'))
    if a.render_log is None: a.render_log = a.ass.parent / 'render.log'
    if a.output.exists() or a.output.with_suffix('.evidence').exists(): p.error('报告或证据目录已存在，请使用新名字')
    a.output.parent.mkdir(parents=True, exist_ok=True)
    report = Report(a)
    try: report.execute()
    except (OSError, ValueError, KeyError, TypeError) as e:
        report.note(list(RULES), NOT_CHECKED, f'输入结构或检查出错，后面的检查没跑完: {type(e).__name__}: {e}')
    result = report.write()
    print(f'{a.output} (exit {result})')
    return result


if __name__ == '__main__':
    sys.exit(main())
