import json, pathlib, sys, tempfile, unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / 'travel-vlog-editor' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import check_reuse, check_place_gps, check_timing, check_sync


class Reuse(unittest.TestCase):
    def test_plan_overlap_is_found_and_marked_reuse_is_not(self):
        plan = [dict(source='a.mp4', start=0, end=5), dict(source='a.mp4', start=4, end=9),
                dict(source='a.mp4', start=20, end=25, reuse=True), dict(source='a.mp4', start=21, end=26),
                dict(source='b.mp4', start=0, end=5)]
        found = check_reuse.overlaps(check_reuse.shots(plan))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['overlap'], 1.0)

    def test_small_overlap_is_tolerated(self):
        plan = [dict(source='a.mp4', start=0, end=5), dict(source='a.mp4', start=4.7, end=9)]
        self.assertEqual(check_reuse.overlaps(check_reuse.shots(plan)), [])

    def test_renderer_edl_format(self):
        edl = dict(chapters=[dict(title='x', segments=[dict(i=7, **{'in': 3, 'dur': 4})]),
                             dict(title='y', segments=[dict(i=7, **{'in': 5, 'dur': 4}), dict(image=True, file='map.png', dur=3)])])
        found = check_reuse.overlaps(check_reuse.shots(edl))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['source'], '7')

    def test_cli_exit_code(self):
        # SEL-01: reuse is a note (exit 0); --strict restores the old gate
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 'plan.json'
            p.write_text(json.dumps([dict(source='a.mp4', start=0, end=5), dict(source='a.mp4', start=1, end=6)]))
            self.assertEqual(check_reuse.main([str(p)]), 0)
            self.assertEqual(check_reuse.main([str(p), '--strict']), 1)
            p.write_text(json.dumps([dict(source='a.mp4', start=0, end=5)]))
            self.assertEqual(check_reuse.main([str(p), '--strict']), 0)


class PlaceGps(unittest.TestCase):
    def setUp(self):
        self.index = {0: 'clip0.mp4', 1: 'clip1.mp4', 2: 'clip2.mp4'}
        self.coords = {'clip0.mp4': (10.0187, 19.9861), 'clip1.mp4': (10.0, 20.0)}  # synthetic: a station and a shrine about 2.6 km apart
        self.places = {'甲城 · 丙山神社': dict(lat=10.0, lon=20.0, kind='sight'),
                       '甲城站': dict(lat=10.0187, lon=19.9861, kind='hub')}

    def test_label_on_the_transit_shot_is_too_far(self):
        edl = dict(chapters=[dict(place='甲城 · 丙山神社', segments=[dict(i=0, **{'in': 0, 'dur': 6}), dict(i=1, **{'in': 0, 'dur': 6})])])
        rows = check_place_gps.check(edl, self.index, self.coords, self.places)
        self.assertEqual(rows[0]['status'], 'too_far')
        self.assertGreater(rows[0]['distance_m'], 1500)

    def test_place_delay_moves_the_label_to_the_arrival_shot(self):
        edl = dict(chapters=[dict(place='甲城 · 丙山神社', place_delay=6.5,
                                  segments=[dict(i=0, **{'in': 0, 'dur': 6}), dict(i=1, **{'in': 0, 'dur': 6})])])
        rows = check_place_gps.check(edl, self.index, self.coords, self.places)
        self.assertEqual(rows[0]['status'], 'ok')

    def test_per_shot_place_hub_radius_unmapped_and_no_gps(self):
        edl = dict(chapters=[dict(segments=[dict(i=0, place='甲城站', **{'in': 0, 'dur': 6}),
                                            dict(i=1, place='乙寺', **{'in': 0, 'dur': 6}),
                                            dict(i=2, place='甲城站', **{'in': 0, 'dur': 6})])])
        rows = check_place_gps.check(edl, self.index, self.coords, self.places)
        self.assertEqual([r['status'] for r in rows], ['ok', 'unmapped', 'no_gps'])

    def test_same_name_on_two_cards(self):
        coords = {'card1/C0001.MP4': (10.0187, 19.9861), 'card2/C0001.MP4': (10.0, 20.0)}
        index = {0: 'card2/C0001.MP4', 1: 'C0001.MP4'}
        edl = dict(chapters=[dict(segments=[dict(i=0, place='甲城 · 丙山神社', **{'in': 0, 'dur': 6}),
                                            dict(i=1, place='甲城 · 丙山神社', **{'in': 0, 'dur': 6})])])
        rows = check_place_gps.check(edl, index, coords, self.places)
        self.assertEqual([r['status'] for r in rows], ['ok', 'ambiguous'])

    def test_same_name_without_gps_keeps_its_identity(self):
        with tempfile.TemporaryDirectory() as d:
            c = pathlib.Path(d) / 'coords.csv'
            c.write_text('File,Lat,Lon\ncard1/C0001.MP4,10.0,20.0\ncard2/C0001.MP4,,\n', encoding='utf-8')
            coords = check_place_gps.read_coords(c)
        index = {0: 'card2/C0001.MP4', 1: 'C0001.MP4'}
        edl = dict(chapters=[dict(segments=[dict(i=0, place='甲城 · 丙山神社', **{'in': 0, 'dur': 6}),
                                            dict(i=1, place='甲城 · 丙山神社', **{'in': 0, 'dur': 6})])])
        rows = check_place_gps.check(edl, index, coords, self.places)
        self.assertEqual([r['status'] for r in rows], ['no_gps', 'ambiguous'])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / 'edl.json').write_text(json.dumps(dict(chapters=[dict(segments=[dict(i=1, place='甲城 · 丙山神社', **{'in': 0, 'dur': 6})])])), encoding='utf-8')
            (d / 'index.csv').write_text('0,clip0.mp4\n1,clip1.mp4\n', encoding='utf-8')
            (d / 'coords.csv').write_text('﻿Episode,Place,Folder,File,Sec,Lat,Lon\nB,x,f,clip1.mp4,5,10.0,20.0\n', encoding='utf-8')
            (d / 'places.json').write_text(json.dumps(self.places, ensure_ascii=False), encoding='utf-8')
            self.assertEqual(check_place_gps.main([str(d / 'edl.json'), str(d / 'index.csv'), str(d / 'coords.csv'), str(d / 'places.json')]), 0)

    def test_cli_exits_1_only_when_gps_contradicts_the_label(self):
        # too_far is broken; an unmapped place (missing data) is not checked; --strict fails both
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / 'index.csv').write_text('0,clip0.mp4\n1,clip1.mp4\n', encoding='utf-8')
            (d / 'coords.csv').write_text('File,Lat,Lon\nclip0.mp4,10.0187,19.9861\nclip1.mp4,10.0,20.0\n', encoding='utf-8')
            (d / 'places.json').write_text(json.dumps(self.places, ensure_ascii=False), encoding='utf-8')
            args = [str(d / 'edl.json'), str(d / 'index.csv'), str(d / 'coords.csv'), str(d / 'places.json')]
            (d / 'edl.json').write_text(json.dumps(dict(chapters=[dict(segments=[dict(i=0, place='甲城 · 丙山神社', **{'in': 0, 'dur': 6})])])), encoding='utf-8')
            self.assertEqual(check_place_gps.main(args), 1)
            (d / 'edl.json').write_text(json.dumps(dict(chapters=[dict(segments=[dict(i=1, place='乙寺', **{'in': 0, 'dur': 6})])])), encoding='utf-8')
            self.assertEqual(check_place_gps.main(args), 0)
            self.assertEqual(check_place_gps.main(args + ['--strict']), 1)


class CheckSyncTest(unittest.TestCase):
    ASS = ('[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
           'Dialogue: 0,0:00:10.00,0:00:12.00,Talk,,0,0,0,,你好，世界\n'
           'Dialogue: 0,0:01:05.50,0:01:07.00,Card,,0,0,0,,not talk\n')

    @staticmethod
    def lines(starts):
        return [(s, s + 2) for s in starts]

    def test_reads_only_talk_lines(self):
        self.assertEqual(check_sync.talk_lines(self.ASS), [(10.0, 12.0)])

    def test_leading_lines_pass(self):
        starts = [10 + 20 * k for k in range(12)]
        report = check_sync.judge(check_sync.match(self.lines(starts), [s + 0.15 for s in starts]))
        self.assertEqual(report['problems'], [])
        self.assertEqual(len(report['per_line']), 12)

    def test_growing_lag_is_drift_and_late(self):
        starts = [10 + 20 * k for k in range(12)]
        onsets = [s + 0.15 - (0.6 if k >= 6 else 0) for k, s in enumerate(starts)]   # a short segment halfway
        statuses = {p['status'] for p in check_sync.judge(check_sync.match(self.lines(starts), onsets))['problems']}
        self.assertEqual(statuses, {'drift', 'late_minute'})

    def test_line_continuing_the_same_speech_is_not_measured(self):
        # second line starts 0.02 s after the first ends, inside one stretch of speech: the only onset is the first line's
        rows = check_sync.match([(663.0, 665.55), (665.57, 667.0), (667.02, 668.6)], [662.9])
        self.assertEqual([r.get('status', 'ok') for r in rows], ['ok', 'continuous', 'continuous'])

    def test_no_voice_found_is_not_certified(self):
        self.assertEqual(check_sync.judge(check_sync.match(self.lines([10, 30]), []))['problems'][0]['status'], 'not_certified')
        self.assertEqual(check_sync.judge([])['problems'][0]['status'], 'not_certified')

    def test_exit_code_only_for_drift(self):
        # SUB-06: subtitles drifting later is broken; a late minute is a note; no voice found is not checked
        self.assertEqual(check_sync.exit_code(dict(problems=[dict(status='drift')])), 1)
        self.assertEqual(check_sync.exit_code(dict(problems=[dict(status='late_minute', minute=3)])), 0)
        self.assertEqual(check_sync.exit_code(dict(problems=[dict(status='not_certified')])), 0)
        self.assertEqual(check_sync.exit_code(dict(problems=[dict(status='late_minute', minute=3)]), strict=True), 1)
        self.assertEqual(check_sync.exit_code(dict(problems=[])), 0)


if __name__ == '__main__':
    unittest.main()


class PlacePicture(unittest.TestCase):
    places = {'丁公园': dict(lat=10.5, lon=20.5, kind='sight')}
    coords = {'a.mp4': (10.5, 20.5), 'b.mp4': (10.5001, 20.5001), 'c.mp4': (10.5104, 20.5023)}
    index = {0: 'a.mp4', 1: 'b.mp4', 2: 'c.mp4'}

    def test_in_place_shot_before_the_label_is_late(self):
        edl = dict(chapters=[dict(segments=[dict(i=0, **{'in': 0, 'dur': 5})]),
                             dict(segments=[dict(i=1, place='丁公园', **{'in': 0, 'dur': 5})])])
        rows = check_place_gps.check(edl, self.index, self.coords, self.places)
        self.assertEqual((rows[0]['status'], rows[0]['first_shot']), ('late', 0))

    def test_picture_verified_shot_passes_only_with_a_note(self):
        edl = dict(chapters=[dict(segments=[dict(i=2, place='丁公园', **{'in': 0, 'dur': 5})])])
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 'places.json'
            p.write_text(json.dumps({'丁公园': dict(lat=10.5, lon=20.5, verified_shots=['c.mp4'])}), encoding='utf-8')
            no_note = check_place_gps.read_places(p)
            p.write_text(json.dumps({'丁公园': dict(lat=10.5, lon=20.5, verified_shots=['c.mp4'],
                                                     note='gate sign in frame')}), encoding='utf-8')
            noted = check_place_gps.read_places(p)
        self.assertEqual(check_place_gps.check(edl, self.index, self.coords, no_note)[0]['status'], 'too_far')
        self.assertEqual(check_place_gps.check(edl, self.index, self.coords, noted)[0]['status'], 'picture_ok')


class Timing(unittest.TestCase):
    def test_stretched_line_fails_and_normal_line_passes(self):
        caps = [dict(source='a.mp4', start=0, end=12, zh='大家都往这走'),
                dict(source='a.mp4', start=20, end=22.5, zh='大家都往这走')]
        self.assertEqual([r['status'] for r in check_timing.check_captions(caps)], ['subtitle_stretch', 'ok'])

    def test_line_ahead_of_the_voice_is_early(self):
        caps = [dict(source='a.mp4', start=10, end=12.6, zh='卖完了'), dict(source='a.mp4', start=20, end=22, zh='好')]
        rows = check_timing.check_captions(caps, {'a.mp4': [11.2, 20.05]})
        self.assertEqual([r['status'] for r in rows], ['early_start', 'ok'])

    def test_voice_within_0_8_s_is_not_early(self):
        caps = [dict(source='a.mp4', start=10, end=12.6, zh='卖完了')]
        rows = check_timing.check_captions(caps, {'a.mp4': [10.65]})
        self.assertEqual([r['status'] for r in rows], ['ok'])

    def test_card_needs_info_at_and_waits_for_it(self):
        facts = [dict(source='a.mp4', start=5, end=9, zh='x'), dict(source='a.mp4', start=5, end=9, zh='x', info_at=8),
                 dict(source='a.mp4', start=8, end=12, zh='x', info_at=8)]
        self.assertEqual([r['status'] for r in check_timing.check_facts(facts)], ['no_info_at', 'info_early', 'ok'])

    def test_voice_onsets_after_silence(self):
        rate = 1000
        samples = [0] * 500 + [8000] * 300 + [0] * 500 + [8000] * 200
        self.assertEqual(check_timing.voice_onsets(samples, rate), [0.5, 1.3])

    def test_counting(self):
        self.assertEqual(check_timing.chars('Sold Out，卖完了！'), 5)

    def test_cli_findings_are_notes(self):
        # SUB-01/02 and INFO-01 findings are notes (exit 0); --strict restores the old gate
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 'captions.json'
            p.write_text(json.dumps([dict(source='a.mp4', start=0, end=12, zh='大家都往这走')], ensure_ascii=False), encoding='utf-8')
            self.assertEqual(check_timing.main([str(p)]), 0)
            self.assertEqual(check_timing.main([str(p), '--strict']), 1)


class Followups(unittest.TestCase):
    def test_line_without_any_onset_is_not_certified(self):
        caps = [dict(source='a.mp4', start=0, end=2, zh='好的')]
        self.assertEqual(check_timing.check_captions(caps, {'a.mp4': [10]})[0]['status'], 'no_onset')
        self.assertEqual(check_timing.check_captions(caps, {})[0]['status'], 'no_onset')

    def test_cap_uses_an_available_language(self):
        self.assertAlmostEqual(check_timing.cap(check_timing.spoken(dict(en='We are here now'), ['en'])), 0.35 * 4 + 1.2)

    def test_highlight_teaser_is_not_counted_as_early_arrival(self):
        places = {'P': dict(lat=10.5, lon=20.5, kind='sight')}
        coords, index = {'a.mp4': (10.5, 20.5), 'b.mp4': (10.5001, 20.5001)}, {0: 'a.mp4', 1: 'b.mp4'}
        edl = dict(chapters=[dict(highlights=True, segments=[dict(i=0, **{'in': 0, 'dur': 2})]),
                             dict(segments=[dict(i=1, place='P', **{'in': 0, 'dur': 5})])])
        self.assertEqual(check_place_gps.check(edl, index, coords, places)[0]['status'], 'ok')
        edl['chapters'][0] = dict(segments=[dict(i=0, highlight=True, **{'in': 0, 'dur': 2})])
        self.assertEqual(check_place_gps.check(edl, index, coords, places)[0]['status'], 'ok')

    def test_checker_follows_the_configured_language_order(self):
        caps = [dict(source='a.mp4', start=0, end=4, en='We are finally here at the station with our bags', ja='到着')]
        self.assertEqual(check_timing.check_captions(caps, languages=('en', 'ja'))[0]['status'], 'ok')
        self.assertEqual(check_timing.check_captions(caps, languages=('ja', 'en'))[0]['status'], 'subtitle_stretch')
