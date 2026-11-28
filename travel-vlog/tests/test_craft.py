import json, pathlib, sys, tempfile, unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / 'travel-vlog-editor' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import check_purpose, check_pace, pace_profile


def shot(src, start, end, **k):
    return dict(source=src, start=start, end=end, **k)


class Purpose(unittest.TestCase):
    def test_missing_purpose_and_repeated_angle(self):
        plan = [shot('a.mp4', 0, 3, purpose='establish', angle='wide', scene='S1'),
                shot('b.mp4', 0, 3, purpose='establish', angle='wide', scene='S1'),
                shot('c.mp4', 0, 3, scene='S1'),
                shot('d.mp4', 0, 3, purpose='detail', angle='close', scene='S1')]
        findings, table = check_purpose.check(check_purpose.shots(plan))
        self.assertEqual(sorted(f['kind'] for f in findings), ['no_purpose', 'same_purpose_angle'])
        self.assertFalse(table['S1']['ok'])  # establish + detail only

    def test_rating_reason_and_talk_cutaway(self):
        plan = [shot('a.mp4', 0, 3, purpose='subject', rating=2, scene='S1'),
                shot('a.mp4', 10, 13, purpose='subject', rating=2, reason='only coverage', scene='S1'),
                shot('b.mp4', 0, 15, mode='talk', purpose='talk', scene='S1'),
                shot('b.mp4', 20, 35, mode='talk', purpose='talk', scene='S1',
                     cutaway=[dict(source='c.mp4', start=0, end=3, at=12)]),
                shot('b.mp4', 40, 55, mode='talk', purpose='talk', scene='S1', cutaway='face'),
                shot('b.mp4', 60, 72, mode='talk', purpose='talk', scene='S1'),                       # 12 s: not over 12
                shot('b.mp4', 80, 140, mode='talk', purpose='talk', scene='S1', cutaway='camera_move')]  # the picture moves
        findings, _ = check_purpose.check(check_purpose.shots(plan))
        self.assertEqual(sorted(f['kind'] for f in findings), ['low_rating_no_reason', 'talk_no_cutaway', 'talk_no_cutaway'])
        self.assertEqual([f['where'] for f in findings if f['kind'] == 'talk_no_cutaway'], ['shot 2', 'shot 4'])
        # the old 8 s rule is still available as a parameter
        findings, _ = check_purpose.check(check_purpose.shots(plan), talk_max=8.0)
        self.assertIn('shot 5', [f['where'] for f in findings if f['kind'] == 'talk_no_cutaway'])

    def test_scene_grammar_passes_with_three_purposes_and_edl_format(self):
        edl = dict(chapters=[dict(title='S1', segments=[
            dict(i=1, purpose='establish', angle='wide', **{'in': 0, 'dur': 3}),
            dict(i=2, purpose='subject', angle='medium', **{'in': 0, 'dur': 4}),
            dict(image=True, file='map.png', dur=3),
            dict(i=3, purpose='reaction', angle='close', **{'in': 0, 'dur': 2})])])
        findings, table = check_purpose.check(check_purpose.shots(edl))
        self.assertEqual(findings, [])
        self.assertTrue(table['S1']['ok'])

    def test_cli_exit_code(self):
        # a missing purpose / scene tag is "not checked", never a failure; --strict restores the old gate
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 'plan.json'
            p.write_text(json.dumps([shot('a.mp4', 0, 3)]))
            self.assertEqual(check_purpose.main([str(p)]), 0)
            self.assertEqual(check_purpose.main([str(p), '--strict']), 1)
            p.write_text(json.dumps([shot('a.mp4', 0, 30, mode='talk', purpose='talk', scene='S1')]))   # talk_no_cutaway: a note
            self.assertEqual(check_purpose.main([str(p)]), 0)
            p.write_text(json.dumps([shot('a.mp4', 0, 3, purpose='detail', scene='S1')]))
            self.assertEqual(check_purpose.main([str(p), '--strict']), 0)

    def test_scene_required_cutaway_late_and_long_establish(self):
        plan = [shot('a.mp4', 0, 3, purpose='detail'),
                shot('b.mp4', 0, 15, mode='talk', purpose='talk', scene='S1', cutaway=[dict(source='c.mp4', start=0, end=2, at=13)]),
                shot('d.mp4', 0, 6, purpose='establish', angle='wide', scene='S1'),
                shot('e.mp4', 0, 6, purpose='establish', angle='wide', scene='S1', reason='the whole gate must be read')]
        findings, table = check_purpose.check(check_purpose.shots(plan))
        self.assertEqual(sorted(f['kind'] for f in findings), ['establish_over_4s', 'no_scene', 'same_purpose_angle', 'talk_no_cutaway'])
        self.assertEqual([f for f in findings if f['kind'] == 'establish_over_4s'][0]['limit'], 4.0)
        self.assertEqual(table['_unchecked'], dict(no_angle=2, no_rating=4))

    def test_establish_with_the_first_line_over_it_gets_8_seconds(self):
        plan = [shot('d.mp4', 0, 7, purpose='establish', scene='S1', person=True),              # 7 s with the user heard: fine
                shot('d.mp4', 10, 19, purpose='establish', scene='S1', mode='talk'),            # 9 s even with talk: over
                shot('d.mp4', 20, 25, purpose='establish', scene='S1')]                         # 5 s silent: over 4
        findings, _ = check_purpose.check(check_purpose.shots(plan))
        self.assertEqual([(f['where'], f['limit']) for f in findings if f['kind'] == 'establish_over_4s'],
                         [('shot 1', 8.0), ('shot 2', 4.0)])


class Pace(unittest.TestCase):
    def test_transition_budget_counts_passage_and_establish(self):
        plan = [shot('a.mp4', 0, 10, mode='talk', purpose='talk', scene='A'),
                shot('a.mp4', 10, 13, purpose='passage', scene='A'),
                shot('b.mp4', 0, 4, purpose='passage', scene='B'),
                shot('b.mp4', 4, 7, purpose='establish', scene='B'),
                shot('b.mp4', 7, 12, purpose='subject', scene='B')]
        captions = [dict(start=0, end=9.5)]  # last word at 9.5 s on the timeline
        shots = check_pace.layout(plan)
        found = check_pace.transitions(shots, captions, 4.0)
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0]['gap'], 20 - 9.5)
        self.assertEqual(found[0]['first_content'], 'shot 4')
        # a travel leg that is content stays out of the budget
        plan[2]['content_reason'] = 'user talks on the train'
        self.assertEqual(check_pace.transitions(check_pace.layout(plan), captions, 4.0), [])

    def test_overlays_on_the_first_shot_fit_the_budget(self):
        plan = [shot('a.mp4', 0, 6, purpose='subject', scene='A'),
                shot('b.mp4', 0, 3, purpose='establish', scene='B', place='X'),
                shot('b.mp4', 3, 8, purpose='subject', scene='B')]
        self.assertEqual(check_pace.transitions(check_pace.layout(plan), [], 4.0), [])

    def test_empty_window_and_climax_exemption(self):
        plan = [shot('a.mp4', 0, 3, purpose='detail', scene='A'),
                shot('a.mp4', 3, 65, purpose='subject', scene='A'),
                shot('b.mp4', 0, 60, purpose='climax', scene='A'),
                shot('c.mp4', 0, 2, purpose='detail', scene='A')]
        found = check_pace.empty_windows(check_pace.layout(plan), [], [], 30.0)
        self.assertEqual([f['t_start'] for f in found], [30.0])  # 90–120 is inside the climax hold
        self.assertEqual(check_pace.empty_windows(check_pace.layout(plan), [dict(start=31, end=33)], [], 30.0), [])

    def test_nobody_run_and_card_spacing(self):
        # talking for 50 s is a person run, never a finding; 45 s of B-roll without the user is
        plan = [shot('a.mp4', 0, 25, mode='talk', purpose='talk', scene='A'),
                shot('a.mp4', 25, 50, mode='talk', purpose='talk', scene='A'),
                shot('b.mp4', 0, 20, purpose='subject', scene='A'),
                shot('c.mp4', 0, 25, purpose='detail', scene='A')]
        runs = check_pace.nobody_runs(check_pace.layout(plan), 30.0)
        self.assertEqual([(r['kind'], r['t_start'], r['seconds']) for r in runs], [('nobody_run', 50.0, 45.0)])
        # a caption over the B-roll splits the run at its own seconds: 50-70 and 72-95 are both under 30
        self.assertEqual(check_pace.nobody_runs(check_pace.layout(plan), 30.0, [dict(start=70, end=72)]), [])
        # ... but a 2 s caption at the start of the B-roll does not hide the 43 s after it
        found = check_pace.nobody_runs(check_pace.layout(plan), 30.0, [dict(start=50, end=52)])
        self.assertEqual([(f['t_start'], f['seconds']) for f in found], [(52.0, 43.0)])
        # `person: true` on the first B-roll shot leaves 70-95 = 25 s
        plan[2]['person'] = True
        self.assertEqual(check_pace.nobody_runs(check_pace.layout(plan), 30.0), [])
        facts = [dict(start=10, end=14), dict(start=30, end=34), dict(start=34.5, end=38), dict(start=100, end=104)]
        found = check_pace.card_spacing(facts, 45.0)
        self.assertEqual(len(found), 2)
        self.assertTrue(found[1]['back_to_back'])
        self.assertEqual(check_pace.card_lengths([dict(start=0, end=7), dict(start=20, end=25)], 6.0)[0]['seconds'], 7.0)
        # INFO-02: by default only cards on screen together count; no length cap
        self.assertEqual([f['second'] for f in check_pace.card_spacing(facts, 0.0)], [34.5])
        self.assertEqual(check_pace.card_lengths([dict(start=0, end=30)], 0.0), [])

    def test_immersive_passages_have_their_own_limits(self):
        plan = [shot('a.mp4', 0, 45, purpose='passage', scene='A', immersive=True),
                shot('t.mp4', 0, 5, mode='talk', purpose='talk', scene='A'),
                shot('b.mp4', 0, 70, purpose='passage', scene='A', immersive=True),
                shot('t.mp4', 5, 10, mode='talk', purpose='talk', scene='A'),
                shot('c.mp4', 0, 20, purpose='passage', scene='A', immersive=True)]
        found = check_pace.nobody_runs(check_pace.layout(plan), 30.0)
        self.assertEqual(sorted(f['kind'] for f in found), ['immersive_over_60s', 'immersive_too_many'])
        self.assertEqual([f for f in found if f['kind'] == 'immersive_over_60s'][0]['seconds'], 70.0)
        # a climax shot breaks a run and is never counted
        plan = [shot('a.mp4', 0, 20, purpose='subject', scene='A'), shot('k.mp4', 0, 60, purpose='climax', scene='A'),
                shot('b.mp4', 0, 20, purpose='subject', scene='A')]
        self.assertEqual(check_pace.nobody_runs(check_pace.layout(plan), 30.0), [])

    def test_moving_passage_gets_the_longer_budget(self):
        plan = [shot('a.mp4', 0, 10, mode='talk', purpose='talk', scene='A'),
                shot('a.mp4', 10, 13, purpose='passage', scene='A', moving=True),
                shot('b.mp4', 0, 4, purpose='passage', scene='B', moving=True),
                shot('b.mp4', 4, 9, purpose='subject', scene='B', promise=True)]   # promise marked so STORY-03 runs
        captions = [dict(start=0, end=9.5)]
        shots = check_pace.layout(plan)
        self.assertEqual(check_pace.transitions(shots, captions, 4.0, 10.0), [])          # 7.5 s of moving footage
        found = check_pace.transitions(shots, captions, 4.0)                              # no moving tier
        self.assertEqual((found[0]['gap'], found[0]['budget']), (7.5, 4.0))
        plan[2]['moving'] = False                                                          # one static transit shot: 4 s applies
        found = check_pace.transitions(check_pace.layout(plan), captions, 4.0, 10.0)
        self.assertEqual((found[0]['budget'], found[0]['moving']), (4.0, False))
        self.assertEqual(check_pace.check(shots, captions, [], 4.0, 30.0, 30.0, 120.0, 10.0), [])

    def test_lines_strips_titles_and_promise(self):
        facts = [dict(start=10, end=13, kind='line'), dict(start=20, end=24.5, kind='line'), dict(start=30, end=35), dict(start=40, end=45)]
        self.assertEqual([f['seconds'] for f in check_pace.line_lengths(facts, 3.0)], [4.5])
        # lines are not cards: with --card-gap 120 only the two cards 10 s apart are reported, by default (gap 0) nothing is
        shots = check_pace.layout([shot('a.mp4', 0, 100, purpose='subject', scene='A'), shot('b.mp4', 0, 100, purpose='subject', scene='B', promise=True)])
        found = check_pace.check(shots, [dict(start=0, end=99), dict(start=100, end=199)], facts, card_gap=120.0)
        self.assertEqual(sorted(f['kind'] for f in found), ['card_spacing', 'line_too_long'])
        self.assertEqual([f['kind'] for f in check_pace.check(shots, [dict(start=0, end=99), dict(start=100, end=199)], facts)], ['line_too_long'])
        self.assertFalse(hasattr(check_pace, 'structure_counts'))   # strips / titles are counted, never capped (series-style.md)
        edl = dict(route=['a', 'b', 'c'], chapters=[dict(title='去', stop=0, travel=True, segments=[dict(dur=5)]),
                                                     dict(title='看', stop=1, segments=[dict(dur=5)]),
                                                     dict(title='高潮', stop=2, climax=True, segments=[dict(dur=5)]),
                                                     dict(title='回', stop=2, travel=True, segments=[dict(dur=5)])])
        self.assertEqual(check_pace.overlay_counts(edl), dict(strips=2, titles=2))   # travel scheme: strips on travel chapters only
        self.assertEqual(check_pace.overlay_counts([dict(strip=True), dict(chapter_title=True), dict()]), dict(strips=1, titles=1))
        # TRN-05: the vehicle of every leg is named; no silent train default
        self.assertEqual([f['kind'] for f in check_pace.route_modes(edl)], ['route_mode_missing'])
        self.assertEqual(check_pace.route_modes(dict(edl, route_modes=['plane', 'boat'])), [dict(kind='route_mode_unknown', leg=2, mode='boat')])
        self.assertEqual(check_pace.route_modes(dict(edl, route_modes=['plane', 'train'])), [])
        # STORY-03: the promise segment is 20 % of the runtime and starts after the half-way mark
        plan = [shot('a.mp4', 0, 60, purpose='subject', scene='A'), shot('b.mp4', 0, 30, purpose='subject', scene='B', promise=True),
                shot('c.mp4', 0, 10, purpose='subject', scene='C')]
        found, marked = check_pace.promise(check_pace.layout(plan))
        self.assertTrue(marked)
        self.assertEqual(found, [])                                                   # 30/100 from 60 %
        # unmarked is reported (qa_report: not checked), never silently passed; fragments do not add up: 60–70 + 80–90 is two runs of 10 %
        self.assertEqual(check_pace.promise(check_pace.layout([shot('a.mp4', 0, 100, purpose='subject', scene='A')])), ([dict(kind='promise_unmarked')], False))
        frag = [shot('a.mp4', 0, 60, purpose='subject', scene='A'), shot('b.mp4', 0, 10, purpose='subject', scene='B', promise=True),
                shot('c.mp4', 0, 10, purpose='subject', scene='C'), shot('d.mp4', 0, 10, purpose='subject', scene='D', promise=True),
                shot('e.mp4', 0, 10, purpose='subject', scene='E')]
        found, _ = check_pace.promise(check_pace.layout(frag))
        self.assertEqual([(f['kind'], f['seconds'], f['runs']) for f in found], [('promise_short', 10.0, 2)])
        # INFO-08: a one-line text counts as presence for SCN-03, a card does not
        quiet = check_pace.layout([shot('p.mp4', 0, 40, purpose='subject', scene='P'),
                                   shot('q.mp4', 0, 25, purpose='subject', scene='Q', person=True, promise=True)])
        self.assertEqual([f['kind'] for f in check_pace.check(quiet, [], [dict(start=10, end=13, kind='line'), dict(start=25, end=28, kind='line')])], [])
        self.assertEqual([f['kind'] for f in check_pace.check(quiet, [], [dict(start=10, end=13), dict(start=25, end=28)])], ['nobody_run'])
        plan[1] = shot('b.mp4', 0, 15, purpose='subject', scene='B', promise=True)
        plan[0]['promise'] = True
        found, _ = check_pace.promise(check_pace.layout(plan))
        self.assertEqual(sorted(f['kind'] for f in found), ['promise_early'])          # 75 % but starts at 0
        plan[0]['promise'] = False
        found, _ = check_pace.promise(check_pace.layout(plan))
        self.assertEqual([(f['kind'], f['share']) for f in found], [('promise_short', round(15 / 85, 3))])
        self.assertEqual(check_pace.promise(check_pace.layout([shot('a.mp4', 0, 10, purpose='subject', scene='A')])), ([dict(kind='promise_unmarked')], False))   # unmarked is reported, not passed
        # a single-subject episode marks every shot: the whole runtime is the promise, no promise_early
        whole = [shot('a.mp4', 0, 40, purpose='subject', scene='A', promise=True), shot('b.mp4', 0, 60, purpose='subject', scene='B', promise=True)]
        self.assertEqual(check_pace.promise(check_pace.layout(whole)), ([], True))

    def test_source_relative_mapping_and_cli(self):
        plan = [shot('a.mp4', 10, 20, mode='talk', purpose='talk', scene='A'), shot('b.mp4', 0, 5, purpose='subject', scene='B', promise=True)]
        shots = check_pace.layout(plan)
        mapped = check_pace.to_timeline([dict(source='a.mp4', start=12, end=15), dict(source='b.mp4', start=1, end=2)], shots)
        self.assertEqual([(c['start'], c['end']) for c in mapped], [(2.0, 5.0), (11.0, 12.0)])
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / 'plan.json').write_text(json.dumps(plan))
            (d / 'captions.json').write_text(json.dumps([dict(source='a.mp4', start=12, end=19, zh='x')]))  # last word 1 s before scene B
            self.assertEqual(check_pace.main([str(d / 'plan.json'), '--captions', str(d / 'captions.json'), '--captions-source-relative']), 0)

    def test_cli_findings_are_notes(self):
        # TRN-03 / SCN-03 / STORY-03 / TRN-05: every check_pace finding is a note (exit 0); --strict restores the old gate
        edl = dict(route=['a', 'b'], chapters=[dict(title='A', stop=0, segments=[dict(i=1, purpose='subject', **{'in': 0, 'dur': 50})]),
                                               dict(title='B', stop=1, segments=[dict(i=2, purpose='subject', **{'in': 0, 'dur': 5})])])
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 'edl.json'
            p.write_text(json.dumps(edl))
            kinds = {f['kind'] for f in check_pace.route_modes(edl)}
            self.assertEqual(kinds, {'route_mode_missing'})
            self.assertEqual(check_pace.main([str(p)]), 0)
            self.assertEqual(check_pace.main([str(p), '--strict']), 1)


    def test_single_scene_is_reported_not_passed_and_edl_is_laid_out(self):
        plan = [shot('a.mp4', 0, 5, purpose='subject', scene='A'), shot('b.mp4', 0, 5, purpose='subject', scene='A')]
        self.assertEqual(check_pace.transitions(check_pace.layout(plan), [], 4.0)[0]['kind'], 'transition_check_empty')
        edl = dict(chapters=[dict(title='A', segments=[dict(i=1, purpose='subject', **{'in': 0, 'dur': 5}),
                                                       dict(image=True, file='map.png', dur=6, purpose='passage')]),
                             dict(title='B', segments=[dict(i=2, purpose='subject', **{'in': 0, 'dur': 5})])])
        shots = check_pace.layout(edl)
        self.assertEqual([(s['timeline'], s['t_end'], s['scene']) for s in shots], [(0.0, 5.0, 'A'), (5.0, 11.0, 'A'), (11.0, 16.0, 'B')])
        found = check_pace.transitions(shots, [], 4.0)
        self.assertEqual((found[0]['kind'], found[0]['gap']), ('transition_over_budget', 6.0))


class Profile(unittest.TestCase):
    def test_metrics_from_cuts_and_speech(self):
        cuts = [2, 4, 6, 20, 40, 70]
        speech = [(8, 18), (18.5, 30), (50, 55)]
        m = pace_profile.metrics(90, cuts, speech)
        self.assertEqual(m['first_speech_s'], 8)
        self.assertEqual(m['cuts_first_30s'], 4)
        self.assertEqual(m['shots'], 7)
        self.assertEqual(m['longest_talk_without_cut_s'], 12.0)   # 8–20 then a cut at 20
        self.assertEqual(m['longest_quiet_s'], 20.0)              # 70–90 with no cut and no speech
        self.assertEqual(m['speech_gap_p50'], 20.0)
        self.assertAlmostEqual(m['talk_share'], 0.3)  # 8–30 merged (gap 0.5 s) + 50–55
        self.assertIsNone(m['cards_per_min'])
        self.assertEqual(pace_profile.metrics(90, cuts, speech, cards=3)['cards_per_min'], 2.0)

    def test_srt_parsing_and_compare_table(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 's.srt'
            p.write_text('1\n00:00:01,000 --> 00:00:03,500\nhi\n\n2\n00:00:03,800 --> 00:00:05,000\nthere\n', encoding='utf-8')
            self.assertEqual(pace_profile.srt_speech(p), [(1.0, 3.5), (3.8, 5.0)])
        table = pace_profile.compare([dict(name='a', asl_s=2.1), dict(name='b', asl_s=3.4)])
        self.assertIn('| asl_s | 2.1 | 3.4 |', table)

    def test_merge_gap(self):
        self.assertEqual(pace_profile.merge([(0, 1), (1.5, 2), (5, 6)]), [(0, 2), (5, 6)])

    def test_first_sustained_speech_skips_a_cold_open_followed_by_silence(self):
        # one spoken line, then a silent title and montage, then the body at 38 s
        speech = [(0.0, 6.0), (38.0, 50.0), (52.0, 60.0), (63.0, 80.0)]
        self.assertEqual(pace_profile.first_sustained_speech(speech, 300), 38.0)
        # three teaser lines with short gaps then the body: the first line counts
        self.assertEqual(pace_profile.first_sustained_speech([(0.5, 4), (6, 9), (11, 14), (16, 40)], 300), 0.5)
        # a single line near the end followed by silence to the end is not sustained
        self.assertIsNone(pace_profile.first_sustained_speech([(100.0, 103.0)], 300))
        m = pace_profile.metrics(300, [10, 20], speech)
        self.assertEqual((m['first_speech_s'], m['first_sustained_speech_s']), (0.0, 38.0))

    def test_ass_shares_and_timeline_shots(self):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / 's.ass').write_text(
                '[Events]\nDialogue: 0,0:00:00.00,0:00:10.00,Talk,,0,0,0,,a\nDialogue: 0,0:00:30.00,0:00:35.00,Talk,,0,0,0,,b\n'
                'Dialogue: 0,0:00:12.00,0:00:20.00,VO,,0,0,0,,ai\nDialogue: 0,0:00:05.00,0:00:11.00,PlaceJP,,0,0,0,,p\n'
                'Dialogue: 0,0:00:10.00,0:00:19.00,Card,,0,0,0,,c\n', encoding='utf-8')
            groups = pace_profile.ass_groups(pace_profile.ass_events(d / 's.ass'))
            self.assertEqual(groups['talk'], [(0.0, 10.0), (30.0, 35.0)])
            m = pace_profile.metrics(100, [10, 50], groups['talk'] + groups['vo'], ass=groups)
            self.assertAlmostEqual(m['own_voice_share'], 0.15)
            self.assertAlmostEqual(m['vo_share'], 0.08)
            self.assertAlmostEqual(m['overlay_share'], 0.14)     # 5–19 merged
            self.assertEqual(m['longest_no_own_voice_s'], 65.0)  # 35–100
            (d / 'timeline.json').write_text(json.dumps(dict(chapters=[dict(segments=[dict(dur=3), dict(dur=4.5), dict(image=True, dur=2)]),
                                                                          dict(segments=[dict(dur=10)])])))
            self.assertEqual(pace_profile.shots_from_timeline(d / 'timeline.json'), [3.0, 7.5, 9.5])
            (d / 'plan.json').write_text(json.dumps([dict(source='a', start=0, end=5), dict(source='b', start=2, end=4)]))
            self.assertEqual(pace_profile.shots_from_timeline(d / 'plan.json'), [5.0])
            (d / 'c.txt').write_text('1.5\n3.25 extra\n\n1.5\n')
            self.assertEqual(pace_profile.cuts_from_file(d / 'c.txt'), [1.5, 3.25])
        table = pace_profile.compare([dict(name='a', asl_s=2.1, own_voice_share=0.4), dict(name='b', asl_s=3.4)])
        self.assertIn('| own_voice_share | 0.4 |  |', table)
        self.assertNotIn('vo_share', table)  # columns nobody filled are left out


if __name__ == '__main__':
    unittest.main()
