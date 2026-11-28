import json, pathlib, sys, tempfile, unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / 'travel-vlog-editor' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import check_speech

HEAD = '[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'


def ass(lines):
    return HEAD + ''.join(f'Dialogue: 1,{a},{b},{st},,0,0,0,,{t}\n' for a, b, st, t in lines)


class Speech(unittest.TestCase):
    def events(self, lines):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 's.ass'; p.write_text(ass(lines), encoding='utf-8')
            return check_speech.read_ass(p)

    def test_card_before_its_name_is_said(self):
        ev = self.events([('0:00:10.00', '0:00:18.00', 'Card', '丙岛灯塔 Bingdao Light\\N建在甲城北岸'),
                          ('0:00:20.00', '0:00:23.00', 'Talk', '丙岛灯塔是全国最老的灯塔')])
        self.assertEqual([f['status'] for f in check_speech.check_cards(ev)], ['card_before_said'])

    def test_card_after_its_name_passes(self):
        ev = self.events([('0:00:20.00', '0:00:23.00', 'Talk', '丙岛灯塔是全国最老的灯塔'),
                          ('0:00:23.50', '0:00:31.00', 'Card', '丙岛灯塔 Bingdao Light\\N建在甲城北岸')])
        self.assertEqual(check_speech.check_cards(ev), [])

    def test_fact_question_needs_a_card(self):
        ev = self.events([('0:01:00.00', '0:01:03.00', 'Talk', '这也是全国前十高的灯塔？')])
        self.assertEqual([f['status'] for f in check_speech.check_cards(ev)], ['question_no_card'])
        ev = self.events([('0:01:00.00', '0:01:03.00', 'Talk', '要用护照吗？')])   # not a fact question
        self.assertEqual(check_speech.check_cards(ev), [])

    def test_question_card_comes_within_a_second(self):
        q = ('0:01:00.00', '0:01:03.00', 'Talk', '这也是全国前十高的灯塔？')
        ev = self.events([q, ('0:01:06.00', '0:01:12.00', 'Card', '丙岛灯塔\\N全国第五高')])
        self.assertEqual([(f['status'], f['card_at']) for f in check_speech.check_cards(ev)], [('question_card_late', 66.0)])
        ev = self.events([q, ('0:01:03.60', '0:01:09.00', 'Card', '丙岛灯塔\\N全国第五高')])   # INFO-07: within 1 s of the question's end
        self.assertEqual(check_speech.check_cards(ev), [])
        # INFO-02 queue: a card still on screen until 70 s goes first; the answer at 70.5 s is on time
        ev = self.events([('0:00:58.00', '0:01:10.00', 'Card', '提示\\N注意脚下'), q, ('0:01:10.50', '0:01:16.00', 'Card', '丙岛灯塔\\N全国第五高')])
        self.assertEqual(check_speech.check_cards(ev), [])

    def test_label_contradicted_by_speech(self):
        places = {'甲城 · 乙港码头': {'zh': '甲城乙港码头'}, '甲城 · 火车站': {'zh': '甲城火车站'}}
        ev = self.events([('0:05:42.40', '0:05:50.00', 'PlaceJP', '甲城乙港码头'),
                          ('0:05:43.80', '0:05:45.90', 'Talk', '甲城火车站')])
        found = check_speech.check_places(ev, places)
        self.assertEqual(found[0]['status'], 'place_said_elsewhere')
        self.assertEqual(found[0]['said'], ['甲城 · 火车站'])   # the shared town name 甲城 names neither

    def test_cut_inside_a_word(self):
        cuts = [dict(source='a.mp4', out=44.3, t=342), dict(source='a.mp4', out=60.5, t=400),
                dict(source='a.mp4', out=50.0, t=500, clip_end=True)]
        words = {'a.mp4': [[43.9, 44.4, 'C'], [44.4, 44.7, 'M'], [49.8, 50.3, '走']]}
        st = [f['status'] for f in check_speech.check_cuts(cuts, words)]
        self.assertEqual(st, ['voice_at_cut', 'clip_end'])
        self.assertEqual(check_speech.check_cuts([dict(source='b.mp4', out=1)], words)[0]['status'], 'no_words')

    def test_cut_inside_a_word_is_broken_a_short_breath_is_a_note(self):
        words = {'a.mp4': [[43.9, 44.4, 'C'], [44.4, 44.7, 'M'], [61.0, 61.4, '走']]}
        inside, breath = check_speech.check_cuts([dict(source='a.mp4', out=44.3, t=342), dict(source='a.mp4', out=60.0, t=400)], words)
        self.assertTrue(inside['inside_word'])
        self.assertFalse(breath['inside_word'])            # the next word only starts 1 s after the cut
        self.assertTrue(check_speech.broken(inside))
        self.assertFalse(check_speech.broken(breath))
        self.assertTrue(check_speech.broken(dict(status='place_said_elsewhere')))
        self.assertFalse(check_speech.broken(dict(status='question_no_card')))

    def test_cli_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / 's.ass').write_text(ass([('0:01:00.00', '0:01:03.00', 'Talk', '这也是全国前十高的灯塔？')]), encoding='utf-8')
            self.assertEqual(check_speech.main([str(d / 's.ass')]), 0)                 # question_no_card: a note
            self.assertEqual(check_speech.main([str(d / 's.ass'), '--strict']), 1)
            (d / 'cuts.json').write_text(json.dumps([dict(source='a.mp4', out=44.3, t=342)]), encoding='utf-8')
            (d / 'words.json').write_text(json.dumps({'a.mp4': [[43.9, 44.4, 'C']]}), encoding='utf-8')
            self.assertEqual(check_speech.main([str(d / 's.ass'), '--cuts', str(d / 'cuts.json'), '--words', str(d / 'words.json')]), 1)


if __name__ == '__main__':
    unittest.main()
