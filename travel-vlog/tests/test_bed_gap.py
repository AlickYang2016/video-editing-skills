import array, math, pathlib, sys, tempfile, unittest, wave

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / 'travel-vlog-editor' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import bed_gap


def tone(seconds, amplitude, rate=16000):
    return [int(32767 * amplitude * math.sin(2 * math.pi * 440 * i / rate)) for i in range(int(seconds * rate))]


def write_wav(path, samples, rate=16000):
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array.array('h', samples).tobytes())


class BedGap(unittest.TestCase):
    def test_gap_between_loud_speech_and_quiet_bed(self):
        samples = tone(30, 0.3) + tone(30, 0.03)          # 20 dB apart
        levels = bed_gap.rms_windows(array.array('h', samples), 16000)
        self.assertEqual(len(levels), 60)
        cov = bed_gap.coverage([(0, 30)], 60)
        rep = bed_gap.bed_gap(levels, cov)
        self.assertEqual((rep['speech_windows'], rep['nonspeech_windows']), (30, 30))
        self.assertAlmostEqual(rep['bed_gap_db'], 20.0, delta=0.3)
        self.assertFalse(rep['insufficient'])

    def test_mixed_windows_are_ignored_and_few_windows_are_insufficient(self):
        levels = [-20.0] * 12
        cov = bed_gap.coverage([(0, 5.5)], 12)   # window 5 is half covered: neither speech nor bed
        rep = bed_gap.bed_gap(levels, cov)
        self.assertEqual((rep['speech_windows'], rep['nonspeech_windows']), (5, 6))
        self.assertTrue(rep['insufficient'])
        self.assertEqual(rep['bed_gap_db'], 0.0)

    def test_cli_with_srt_is_a_note_and_strict_restores_the_gate(self):
        # AUD-02: a loud bed is a note (exit 0); only --strict makes it exit 1
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            write_wav(d / 'ok.wav', tone(20, 0.3) + tone(20, 0.03))
            write_wav(d / 'loud.wav', tone(20, 0.3) + tone(20, 0.3))
            (d / 's.srt').write_text('1\n00:00:00,000 --> 00:00:20,000\nhi\n', encoding='utf-8')
            self.assertEqual(bed_gap.main([str(d / 'ok.wav'), '--srt', str(d / 's.srt')]), 0)
            self.assertEqual(bed_gap.main([str(d / 'loud.wav'), '--srt', str(d / 's.srt')]), 0)
            self.assertEqual(bed_gap.main([str(d / 'loud.wav'), '--srt', str(d / 's.srt'), '--strict']), 1)
            self.assertEqual(bed_gap.main([str(d / 'ok.wav'), '--srt', str(d / 's.srt'), '--strict']), 0)

    def test_ass_speech_styles(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 's.ass'
            p.write_text('[Events]\nDialogue: 0,0:00:01.00,0:00:03.00,Talk,,0,0,0,,hi\n'
                         'Dialogue: 0,0:00:05.00,0:00:06.50,VO,,0,0,0,,ai\n'
                         'Dialogue: 0,0:00:07.00,0:00:09.00,Card,,0,0,0,,card\n', encoding='utf-8')
            self.assertEqual(bed_gap.ass_speech(p), [(1.0, 3.0), (5.0, 6.5)])
            self.assertEqual(bed_gap.ass_speech(p, ('Talk',)), [(1.0, 3.0)])


if __name__ == '__main__':
    unittest.main()
