import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'travel-vlog-editor' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import qa_report

ASS = '''[Script Info]
PlayResX: 1920
PlayResY: 1080
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Talk,Arial,32,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,2,20,20,20,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:01.00,Talk,,0,0,0,,这座塔有多高？
'''


def rows_of(text):
    """{row number: outcome} from the report's main table."""
    out = {}
    for line in text.splitlines():
        parts = [p.strip() for p in line.split('|')]
        if len(parts) > 4 and parts[1].isdigit() and int(parts[1]) in qa_report.RULES and parts[2] == qa_report.RULES[int(parts[1])]:
            out[int(parts[1])] = parts[3]
    return out


class ReportTest(unittest.TestCase):
    def technical_pass_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = qa_report.Report.__new__(qa_report.Report)
            report.evidence = root
            report.a = SimpleNamespace(output=root / 'qa.md')
            report.notes = {n: [(qa_report.PASS, 'ok')] for n in qa_report.RULES}
            report.broken, report.timed, report.runs, report.inputs, report.sections = [], [], {}, {}, []
            self.assertEqual(report.write(), 0)
            text = report.a.output.read_text(encoding='utf-8')
            self.assertEqual(set(rows_of(text).values()), {'PASS'})
            return text

    def test_technical_pass_does_not_certify_speech(self):
        text = self.technical_pass_report()
        self.assertIn('Astra 独立实听或人工实听', text)
        for item in ('像真人说话', '语气', '语调', '停顿', '读音', '反 AI 感'):
            self.assertIn(f'| {item} | 未验证 |', text)

    def test_weighted_template_does_not_fill_scores(self):
        text = self.technical_pass_report()
        weights = {'停顿': 35, '读音': 30, '语调': 15, '像真人说话': 10, '语气': 5, '反 AI 感': 5}
        for item, weight in weights.items():
            self.assertIn(f'| {item} | 未验证 | {weight} |', text)
        self.assertIn('未取整总分达到 80', text)
        self.assertIn('时长加权', text)
        self.assertIn('局部修复', text)
        self.assertNotIn('逐项通过才算听审通过', text)

    def test_export_audit_keeps_listening_separate(self):
        import vlog

        media = {'streams': [{'codec_type': kind, 'duration': '10'} for kind in ('video', 'audio')]}
        cfg = {'ffmpeg': 'ffmpeg', 'video_rect': [0, 0, 1920, 1080]}
        with (patch.object(vlog, 'probe', return_value=media),
              patch.object(vlog, 'decode'), patch.object(vlog, 'run') as command):
            command.return_value.stderr = 'I: -16 LUFS Peak: -2 dBFS'
            result = vlog.audit(cfg, Path('clip.mp4'), 10)
        self.assertEqual(result['status'], 'TECHNICAL_PASS_REVIEW_REQUIRED')
        self.assertIn('Full listening (Astra or human)', result['not_certified'])

    def test_missing_and_unreadable_inputs_are_not_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = qa_report.Report.__new__(qa_report.Report)
            report.notes = {n: [] for n in qa_report.RULES}
            report.broken, report.timed, report.runs, report.inputs = [], [], {}, {}
            bad = root / 'sfx_cues.json'
            bad.write_text('{broken', encoding='utf-8')
            report.get('sfx_cues.json', bad, [], [3])
            self.assertEqual(report.notes[3][-1][0], 'NOT_CHECKED')
            report.run('check_place_gps', [15], [], [root / 'index.csv', root / 'coords.csv'])
            self.assertEqual(report.runs['check_place_gps']['state'], 'NOT_CHECKED')
            self.assertEqual({s for s, _ in report.notes[15]}, {'NOT_CHECKED'})
            report.require(root / 'places.json', 'places.json', [4])
            self.assertEqual(report.notes[4][-1][0], 'NOT_CHECKED')
            self.assertEqual(report.broken, [])

    def test_real_cli_notes_missing_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            edl = root / 'edl.json'
            edl.write_text(json.dumps({'chapters': [{'title': '', 'segments': [
                {'i': 1, 'in': 0, 'dur': 5, 'mode': 'talk', 'purpose': 'talk', 'scene': 'test', 'angle': 'wide', 'rating': 4}
            ]}]}), encoding='utf-8')
            ass = root / 'subs.ass'; ass.write_text(ASS, encoding='utf-8')
            out = root / 'qa.md'
            result = qa_report.main([str(edl), '--ass', str(ass), '--video', str(root / 'missing.mp4'), '-o', str(out)])
            text = out.read_text(encoding='utf-8')
            self.assertEqual(result, 1)                      # a question without a card is a note; the film to check is not there: broken
            self.assertIn('| check_reuse | PASS |', text)
            self.assertIn('question_no_card', text)
            rows = rows_of(text)
            self.assertEqual(rows[17], 'NOTE')
            self.assertEqual(rows[29], 'BROKEN')
            self.assertIn('要查的成片不在', text.split('## 提醒')[0])
            first = text.splitlines()[0]                     # the first line says what exit 0 does and does not mean
            self.assertIn('不表示「全都查过了」', first)
            self.assertRegex(first, r'本次有 \d+ 行没查')
            self.assertEqual(sorted(rows), list(range(1, 30)))
            self.assertNotIn('FAIL', set(rows.values()))
            self.assertNotIn('NOT_CERTIFIED', text)
            self.assertIn('缺输入', text)
            self.assertIn('BROKEN（坏了）', text)            # the header explains the outcomes
            self.assertEqual(edl.read_text(encoding='utf-8'), json.dumps(json.loads(edl.read_text(encoding='utf-8'))))
            with self.assertRaises(SystemExit):
                qa_report.main([str(edl), '--ass', str(ass), '--video', str(root / 'missing.mp4'), '-o', str(out)])
            self.assertEqual(out.read_text(encoding='utf-8'), text)

    def test_cli_exits_1_only_for_a_broken_row(self):
        # PLACE-07: the label says the harbour pier while the speaker names the town's railway station: broken
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            edl = root / 'edl.json'
            edl.write_text(json.dumps({'chapters': [{'title': '', 'segments': [{'i': 1, 'in': 0, 'dur': 5, 'mode': 'talk'}]}]}), encoding='utf-8')
            (root / 'places.json').write_text(json.dumps({'甲城 · 乙港码头': {'zh': '甲城乙港码头'}, '甲城 · 火车站': {'zh': '甲城火车站'}},
                                                         ensure_ascii=False), encoding='utf-8')
            ass = root / 'subs.ass'
            ass.write_text(ASS.replace('这座塔有多高？', '甲城火车站') + 'Dialogue: 0,0:00:00.20,0:00:03.00,PlaceJP,,0,0,0,,甲城乙港码头\n', encoding='utf-8')
            out = root / 'qa.md'
            self.assertEqual(qa_report.main([str(edl), '--ass', str(ass), '--video', str(root / 'missing.mp4'), '-o', str(out)]), 1)
            text = out.read_text(encoding='utf-8')
            self.assertEqual(rows_of(text)[16], 'BROKEN')
            self.assertIn('place_said_elsewhere', text.split('## 提醒')[0])   # listed under 坏了

    def test_planning_files_are_optional(self):
        # bookkeeping files (scene sheet, benchmarks folder, SNR list, music / SFX sheets) are tools, not requirements
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ass = root / 'subs.ass'; ass.write_text(ASS, encoding='utf-8')
            edl = root / 'edl.json'
            edl.write_text(json.dumps({'chapters': [{'title': '', 'segments': [{'i': 1, 'in': 0, 'dur': 5, 'mode': 'talk'}]}]}), encoding='utf-8')
            out = root / 'qa.md'
            qa_report.main([str(edl), '--ass', str(ass), '--video', str(root / 'missing.mp4'), '-o', str(out)])
            text = out.read_text(encoding='utf-8')
            rows = rows_of(text)
            for n in (1, 2, 22, 28):
                self.assertEqual(rows[n], '人工抽查')
            for name in ('snr_list.json', 'music_cues.json', 'scene_sheet.md', 'shot_catalog.csv', 'benchmarks'):
                self.assertNotIn('缺输入 ' + name, text)

    def test_classify_broken_note_not_checked(self):
        c = qa_report.classify
        self.assertEqual(c('check_overlap', dict(t=1, first='place', second='card'), [24]), ('BROKEN', [24]))
        self.assertEqual(c('check_sync', dict(status='drift'), [20]), ('BROKEN', [20]))
        self.assertEqual(c('check_sync', dict(status='late_minute'), [20]), ('NOTE', [20]))
        self.assertEqual(c('check_sync', dict(status='not_certified'), [20]), ('NOT_CHECKED', [20]))
        self.assertEqual(c('check_place_gps', dict(status='too_far'), [4, 15]), ('BROKEN', [4, 15]))
        for status in ('unmapped', 'ambiguous', 'no_gps'):
            self.assertEqual(c('check_place_gps', dict(status=status), [4, 15])[0], 'NOT_CHECKED')
        self.assertEqual(c('check_place_gps', dict(status='late'), [4, 15])[0], 'NOTE')
        self.assertIsNone(c('check_place_gps', dict(status='picture_ok'), [4, 15]))
        self.assertEqual(c('check_speech', dict(status='place_said_elsewhere'), [16, 17, 18]), ('BROKEN', [16]))
        self.assertEqual(c('check_speech', dict(status='voice_at_cut', inside_word=True), [16, 17, 18]), ('BROKEN', [18]))
        self.assertEqual(c('check_speech', dict(status='voice_at_cut', inside_word=False), [16, 17, 18]), ('NOTE', [18]))
        self.assertEqual(c('check_speech', dict(status='question_no_card'), [16, 17, 18]), ('NOTE', [17]))
        self.assertEqual(c('check_vad', dict(status='voice_at_cut'), [19]), ('NOTE', [19]))   # acoustic: a list to listen to
        for kind in ('transition_over_budget', 'nobody_run', 'card_spacing', 'immersive_too_many', 'promise_short', 'route_mode_missing'):
            self.assertEqual(c('check_pace', dict(kind=kind), [24])[0], 'NOTE')
        for kind in ('promise_unmarked', 'transition_check_empty'):
            self.assertEqual(c('check_pace', dict(kind=kind), [24])[0], 'NOT_CHECKED')
        for kind in ('no_purpose', 'no_scene'):
            self.assertEqual(c('check_purpose', dict(kind=kind), [23])[0], 'NOT_CHECKED')
        self.assertEqual(c('check_purpose', dict(kind='talk_no_cutaway'), [23])[0], 'NOTE')
        self.assertEqual(c('check_reuse', dict(source='a', overlap=2), [6])[0], 'NOTE')
        self.assertEqual(c('check_timing', dict(kind='caption', status='early_start'), [13, 14]), ('NOTE', [13]))
        self.assertEqual(c('check_timing', dict(kind='card', status='no_info_at'), [13, 14]), ('NOT_CHECKED', [14]))

    def test_technical_notes(self):
        ok = qa_report.technical_notes({'audio': 60.0, 'video': 60.05}, -16.3, -1.4, 0, [])
        self.assertEqual({s for s, _ in ok}, {'PASS'})
        states = lambda notes: [s for s, _ in notes]
        self.assertIn('BROKEN', states(qa_report.technical_notes({'audio': 60.0, 'video': 60.5}, -16.0, -2.0, 0, [])))
        self.assertIn('BROKEN', states(qa_report.technical_notes({'audio': 60.0, 'video': 60.0}, -13.5, -2.0, 0, [])))
        self.assertIn('BROKEN', states(qa_report.technical_notes({'audio': 60.0, 'video': 60.0}, -16.0, -0.5, 0, [])))
        self.assertIn('BROKEN', states(qa_report.technical_notes({'audio': 60.0, 'video': 60.0}, -16.0, -2.0, 0, ['[h264] error while decoding MB'])))
        skipped = qa_report.technical_notes({'audio': 60.0, 'video': 60.0})
        self.assertEqual(states(skipped), ['PASS', 'NOT_CHECKED'])
        self.assertEqual(states(qa_report.technical_notes({'video': 60.0}, -16, -2, 0, []))[0], 'NOT_CHECKED')

    def bare_report(self, video, **args):
        report = qa_report.Report.__new__(qa_report.Report)
        report.notes = {n: [] for n in qa_report.RULES}
        report.broken, report.timed, report.runs, report.inputs = [], [], {}, {}
        report.duration, report.edl = 0, args.pop('edl', {})
        report.a = SimpleNamespace(video=Path(video), skip_decode=True, timeout=60, **args)
        return report

    def probe(self, stdout='', returncode=0):
        return patch.object(qa_report.subprocess, 'run', return_value=subprocess.CompletedProcess([], returncode, stdout, 'Invalid data found'))

    def test_unprobeable_video_is_broken(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'final.mp4'; bad.write_text('not a video', encoding='utf-8')
            report = self.bare_report(bad)
            with self.probe(returncode=1): report.media()
            self.assertEqual(report.notes[29][0][0], 'BROKEN')
            self.assertEqual(len(report.broken), 1)
            report = self.bare_report(bad)
            with self.probe(stdout='garbage'): report.media()        # exit 0 but no JSON: still unreadable
            self.assertEqual(report.notes[29][0][0], 'BROKEN')

    def test_video_without_audio_stream_is_broken(self):
        with tempfile.TemporaryDirectory() as tmp:
            v = Path(tmp) / 'final.mp4'; v.write_bytes(b'\0')
            only_video = json.dumps({'streams': [{'codec_type': 'video', 'duration': '60.0'}], 'format': {'duration': '60.0'}})
            report = self.bare_report(v)
            with self.probe(stdout=only_video): report.media()
            self.assertEqual([s for s, _ in report.notes[29]], ['BROKEN'])
            self.assertIn('音频流', report.notes[29][0][1])
            both = json.dumps({'streams': [{'codec_type': 'video', 'duration': '60.0'}, {'codec_type': 'audio', 'duration': '60.0'}],
                               'format': {'duration': '60.0'}})
            report = self.bare_report(v)
            with self.probe(stdout=both): report.media()
            self.assertNotIn('BROKEN', [s for s, _ in report.notes[29]])

    def test_missing_video_is_broken(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ass = root / 'subs.ass'; ass.write_text(ASS, encoding='utf-8')
            edl = root / 'edl.json'; edl.write_text(json.dumps({'chapters': []}), encoding='utf-8')
            out = root / 'qa.md'
            self.assertEqual(qa_report.main([str(edl), '--ass', str(ass), '--video', str(root / 'nowhere.mp4'), '-o', str(out)]), 1)
            self.assertEqual(rows_of(out.read_text(encoding='utf-8'))[29], 'BROKEN')

    def route_cli(self, root, land, modes=('train',), ll=None):
        import check_routes
        edl = root / 'edl.json'
        stops = ll or {'Stop A': [10.0, 20.0], 'Stop B': [10.0, 21.0]}
        edl.write_text(json.dumps({'chapters': [], 'map': {'route': list(stops), 'modes': list(modes), 'legs': []},
                                   'map_ll': stops}), encoding='utf-8')
        ass = root / 'subs.ass'; ass.write_text(ASS, encoding='utf-8')
        video = root / 'final.mp4'; video.write_bytes(b'\0')
        out = root / 'qa.md'
        ok = json.dumps({'streams': [{'codec_type': 'video', 'duration': '1.0'}, {'codec_type': 'audio', 'duration': '1.0'}], 'format': {'duration': '1.0'}})
        real_run = subprocess.run
        fake = lambda cmd, *a, **k: subprocess.CompletedProcess(cmd, 0, ok, '') if cmd[0] == 'ffprobe' else real_run(cmd, *a, **k)
        with patch.object(check_routes.route_map, 'land', **land), patch.object(qa_report.subprocess, 'run', side_effect=fake):
            result = qa_report.main([str(edl), '--ass', str(ass), '--video', str(video), '-o', str(out), '--skip-decode'])
        return result, out.read_text(encoding='utf-8')

    def test_land_leg_drawn_over_water_is_broken(self):
        # 「你总不可能是海上飘过去的吧」: a train leg across open sea is a factual error on screen
        far_island = [(((0, 0, 1, 1)), [[0, 0], [1, 0], [1, 1], [0, 1]])]
        with tempfile.TemporaryDirectory() as tmp:
            result, text = self.route_cli(Path(tmp), dict(return_value=far_island))
            self.assertEqual((result, rows_of(text)[24]), (1, 'BROKEN'))
            self.assertIn('Stop A -> Stop B', text.split('## 提醒')[0])
        with tempfile.TemporaryDirectory() as tmp:      # a ferry may cross water
            result, text = self.route_cli(Path(tmp), dict(return_value=far_island), modes=('ferry',))
            self.assertNotEqual(rows_of(text)[24], 'BROKEN')
        with tempfile.TemporaryDirectory() as tmp:      # no land data: not checked, not broken
            result, text = self.route_cli(Path(tmp), dict(side_effect=FileNotFoundError('ne_10m_land.geojson')))
            self.assertNotEqual(rows_of(text)[24], 'BROKEN')
            self.assertIn('check_routes 没跑成', text)

    def test_plain_legs_and_waived_cuts_are_listed_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ass = root / 'subs.ass'; ass.write_text(ASS, encoding='utf-8')
            edl = root / 'edl.json'; edl.write_text(json.dumps({'chapters': []}), encoding='utf-8')
            (root / 'render_manifest.json').write_text(json.dumps({'complete': True, 'artifacts': {}, 'effects': {
                'trn05_plain_legs': [{'leg': 2, 'start': 'B', 'end': 'C', 'mode': None}],
                'cut_ok': [{'i': 7, 'reason': 'wind'}]}}), encoding='utf-8')
            (root / 'render.log').write_text('CUT-03 PASS\n  CUT-03 waived seg 7 [1.0-2.0] crosses clause -- cut_ok: wind\n'
                                             'NOTE TRN-05: no known transport for leg(s) 2 B -> C (missing)\n', encoding='utf-8')
            out = root / 'qa.md'
            qa_report.main([str(edl), '--ass', str(ass), '--video', str(root / 'final.mp4'), '-o', str(out)])
            notes = out.read_text(encoding='utf-8').split('## 提醒')[1].split('\n\n|')[0]
            self.assertEqual(notes.count('TRN-05 交通工具没写清'), 1)
            self.assertNotIn('渲染日志: NOTE TRN-05', notes)
            self.assertEqual(notes.count('有理由放行的切点'), 1)
            self.assertNotIn('CUT-03 waived', notes)

    def test_profile_numbers_are_notes_not_failures(self):
        # OPEN-05 / TALK-01 / AUD-08: benchmark numbers are compared, never a failure
        profile = dict(first_sustained_speech_s=5, cuts_first_30s=0, own_voice_share=.5, vo_share=.05,
                       shot_len_p50=6, shot_len_p90=20)
        notes = qa_report.profile_notes(profile)
        self.assertNotIn('BROKEN', [s for s, _ in notes])
        self.assertTrue(any('cuts_first_30s=0' in m for _, m in notes))
        late = qa_report.profile_notes(dict(profile, first_sustained_speech_s=40))
        self.assertIn('NOTE', [s for s, _ in late])
        self.assertNotIn('BROKEN', [s for s, _ in late])
        self.assertIn('NOT_CHECKED', [s for s, _ in qa_report.profile_notes({})])

    def test_compiled_fact_time_is_not_projected_twice(self):
        from check_pace import to_timeline
        f = dict(source='clip', start=10, end=15, timeline_start=100, timeline_end=105)
        self.assertEqual(to_timeline([f], [])[0]['start'], 100)

    def test_staggered_chapter_subtitle_counts_as_one_title(self):
        events = [dict(start=1, end=4, style='Chapter', text='Title'),
                  dict(start=1.3, end=4, style='ChapterSub', text='Subtitle')]
        rows = qa_report.group_events(events, lambda s: s.startswith('Chapter'), staggered=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['start'], 1)
        self.assertIn('Subtitle', rows[0]['text'])
        self.assertEqual(len(qa_report.group_events(events, lambda s: True)), 2)

    def test_exports_retain_missing_evidence_and_actual_lengths(self):
        sys.path.insert(0, str(SCRIPTS / 'project_renderer'))
        from qa_exports import fact, snapshot
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); ass = root / 'source.ass'; ass.write_text(ASS, encoding='utf-8')
            dest = root / 'qa'; dest.mkdir()
            seg = dict(fname='clip', start=0, dur=4, planned_dur=5, ch=0, mode='talk', **{'in': 10})
            card = fact(['A'], (1, 2), [seg], {})
            self.assertIsNone(card['said_at'])
            snapshot(dest, {'chapters': [{'segments': []}]}, [seg], [card], [(1, 'ding.wav', .2)], [], ass, {'clip': 14})
            cuts = json.loads((dest / 'cuts.json').read_text(encoding='utf-8'))
            self.assertEqual(cuts[0]['out'], 14)
            self.assertEqual(cuts[0]['removed_seconds'], 1)
            self.assertTrue(cuts[0]['clip_end'])
            self.assertIsNone(json.loads((dest / 'sfx_cues.json').read_text(encoding='utf-8'))[0]['below_voice_db'])

    def test_renderer_import_does_not_run(self):
        path = SCRIPTS / 'project_renderer'
        with tempfile.TemporaryDirectory() as tmp:
            code = f'import sys; sys.path.insert(0, {str(path)!r}); import render_p, make_covers_A, build_series_plan'
            result = subprocess.run([sys.executable, '-X', 'utf8', '-c', code], cwd=tmp, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_source_onsets_project_across_reuse_and_missing_sources(self):
        shots = [dict(source='1', start=10, end=15, timeline=30, mode='talk'),
                 dict(source='1', start=10, end=15, timeline=80, mode='mute'),
                 dict(source='missing', start=0, end=5, timeline=90, mode='talk')]
        result, missing = qa_report.project_onsets({'clip': [9, 10.2, 14.5, 15.5]}, shots, {'1': 'clip'})
        self.assertEqual(len(result['__timeline__']), 2)
        self.assertAlmostEqual(result['__timeline__'][0], 30.2)
        self.assertAlmostEqual(result['__timeline__'][1], 34.5)
        self.assertEqual(missing, ['missing'])
        from check_timing import check_captions
        checked = check_captions([dict(source='__timeline__', start=30.1, end=31.2, zh='你好')], result)
        self.assertEqual(checked[0]['status'], 'ok')

    def test_all_documented_map_modes_have_icons_and_leg_styles(self):
        sys.path.insert(0, str(SCRIPTS / 'project_renderer'))
        import route_map
        from PIL import Image, ImageDraw, ImageFont
        stops = {'Stop A': (10.0, 20.0), 'Stop B': (10.2, 20.3)}   # synthetic: the stop tables are project data, not in the repository
        with patch.object(route_map, 'land', return_value=[]), patch.object(route_map, 'font', side_effect=lambda *a: ImageFont.load_default()), patch.object(route_map, 'serif', side_effect=lambda *a: ImageFont.load_default()), patch.dict(route_map.LL, stops):
            for mode in ('plane', 'train', 'car', 'bus', 'ferry', 'walk'):
                self.assertIsNotNone(route_map.vehicle(mode).getbbox())
                image, _ = route_map.base(['Stop A', 'Stop B'], [mode])
                route_map.seg_line(ImageDraw.Draw(image), (10, 10), (80, 30), mode, 1)
                self.assertIsNotNone(image.getbbox())
        self.assertNotIn('import render_romaji', (SCRIPTS / 'project_renderer/route_map.py').read_text(encoding='utf-8'))

    def test_cut_pass_requires_transcript_coverage(self):
        sys.path.insert(0, str(SCRIPTS / 'project_renderer'))
        from qa_exports import cut_coverage
        e = {'chapters': [{'segments': [dict(i=1, mode='talk', **{'in': 10, 'dur': 5})]}]}
        self.assertEqual(cut_coverage(e, {1: 'clip'}, lambda _: [])['status'], 'NOT_CHECKED')
        self.assertEqual(cut_coverage(e, {1: 'clip'}, lambda _: [(0, 3, 'elsewhere')])['status'], 'NOT_CHECKED')
        self.assertEqual(cut_coverage(e, {1: 'clip'}, lambda _: [(11, 12, 'speech')])['status'], 'PASS')
        e['chapters'][0]['segments'][0]['snap'] = False
        self.assertEqual(cut_coverage(e, {1: 'clip'}, lambda _: [(11, 12, 'speech')])['status'], 'NOT_CHECKED')

    def test_cover_regeneration_versions_existing_images(self):
        sys.path.insert(0, str(SCRIPTS / 'project_renderer'))
        from make_covers_A import save_cover
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'cover.jpg'; p.write_bytes(b'original')
            out = save_cover(Image.new('RGB', (8, 8), 'white'), str(p))
            self.assertEqual(p.read_bytes(), b'original')
            self.assertEqual(Path(out).name, 'cover_v2.jpg')
            with Image.open(out) as image: self.assertEqual(image.size, (8, 8))

    def test_series_plan_in_builder_work_directory(self):
        sys.path.insert(0, str(SCRIPTS / 'project_renderer'))
        import series_ending
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / 'work'; work.mkdir()
            (work / 'series_plan.json').write_text(json.dumps({'edl_test': {'label': 'Sample', 'ending': {}}}), encoding='utf-8')
            edl = {'chapters': [{'segments': [dict(i=1, **{'in': 0, 'dur': 4})]}]}
            with patch.object(series_ending, 'PROJECT', tmp), patch.dict('os.environ', {}, clear=True):
                result = series_ending.apply_plan(edl, str(work / 'edl_test.json'))
            self.assertEqual(result['label'], 'Sample')
            self.assertEqual(edl['chapters'][0]['segments'][-1]['ending'], 'sign')


if __name__ == '__main__': unittest.main()
