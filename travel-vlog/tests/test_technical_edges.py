"""Row 29 (and the bed_gap gate) of qa_report.py: a value that is not a usable measurement is never reported as PASS.

Offline: ffprobe, ffmpeg and the check scripts are replaced by canned output; nothing is rendered or decoded.
"""
import importlib.util
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'travel-vlog-editor' / 'scripts' / 'qa_report.py'


def load_qa_report():
    """qa_report under a private name. Its two sibling imports are not used by the code tested here, so they are
    stand-ins for the duration of the import only; other test files still get the real modules."""
    speech, pace = ModuleType('check_speech'), ModuleType('check_pace')
    speech.read_ass, speech.kind = (lambda path: []), (lambda style: '')
    pace.layout, pace.to_timeline = (lambda edl: []), (lambda facts, shots: [])
    spec = importlib.util.spec_from_file_location('qa_report_technical_edges', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {'check_speech': speech, 'check_pace': pace}):
        spec.loader.exec_module(module)
    return module


qa = load_qa_report()
NAN, INF = float('nan'), float('inf')
GOOD = {'audio': 60.0, 'video': 60.0}
LOG = '''Input #0, mov,mp4,m4a,3gp,3g2,mj2, from '{name}':
  Duration: 00:01:00.00, start: 0.000000, bitrate: 8000 kb/s
[Parsed_ebur128_0 @ 0000] Summary:

  Integrated loudness:
    I:         {lufs} LUFS
    Threshold: -26.5 LUFS

  True peak:
    Peak:       {peak} dBFS
'''


def states(notes):
    return [state for state, _ in notes]


class TechnicalNotesTest(unittest.TestCase):
    def test_thresholds_are_unchanged(self):
        for audio, expected in ((60.09, 'PASS'), (59.91, 'PASS'), (60.11, 'BROKEN'), (59.89, 'BROKEN')):
            with self.subTest(audio=audio):
                self.assertEqual(states(qa.technical_notes({'audio': audio, 'video': 60.0}))[0], expected)
        for lufs, expected in ((-15.0, 'PASS'), (-17.0, 'PASS'), (-14.9, 'BROKEN'), (-17.1, 'BROKEN')):
            with self.subTest(lufs=lufs):
                self.assertEqual(states(qa.technical_notes(GOOD, lufs, -2.0, 0)), ['PASS', 'PASS', expected, 'PASS'])
        for peak, expected in ((-1.0, 'PASS'), (-0.9, 'BROKEN'), (0, 'BROKEN')):
            with self.subTest(peak=peak):
                self.assertEqual(states(qa.technical_notes(GOOD, -16, peak, 0)), ['PASS', 'PASS', 'PASS', expected])

    def test_unusable_duration_is_not_checked(self):
        for bad in (NAN, INF, -INF, -1.0, None, '60.0', True):
            for durations in ({'audio': bad, 'video': 60.0}, {'audio': 60.0, 'video': bad}, {'audio': bad, 'video': bad}):
                with self.subTest(durations=durations):
                    self.assertEqual(states(qa.technical_notes(durations)), ['NOT_CHECKED', 'NOT_CHECKED'])

    def test_zero_length_streams(self):
        self.assertEqual(states(qa.technical_notes({'audio': 0.0, 'video': 0.0}))[0], 'NOT_CHECKED')
        self.assertEqual(states(qa.technical_notes({'audio': 0.0, 'video': 0.05}))[0], 'NOT_CHECKED')
        # an empty audio stream beside a minute of picture is still a real mismatch
        self.assertEqual(states(qa.technical_notes({'audio': 0.0, 'video': 60.0}))[0], 'BROKEN')

    def test_unusable_loudness_or_peak_is_not_checked(self):
        for bad in (NAN, INF, -INF, '-16', True):
            with self.subTest(bad=bad):
                self.assertEqual(states(qa.technical_notes(GOOD, bad, -2.0, 0)), ['PASS', 'PASS', 'NOT_CHECKED', 'PASS'])
                self.assertEqual(states(qa.technical_notes(GOOD, -16.0, bad, 0)), ['PASS', 'PASS', 'PASS', 'NOT_CHECKED'])

    def test_unusable_value_does_not_hide_a_fault_in_the_other(self):
        self.assertEqual(states(qa.technical_notes(GOOD, NAN, 0.5, 0))[2:], ['NOT_CHECKED', 'BROKEN'])
        self.assertEqual(states(qa.technical_notes(GOOD, -9.0, NAN, 0))[2:], ['BROKEN', 'NOT_CHECKED'])

    def test_missing_measurements_keep_their_meaning(self):
        self.assertEqual(states(qa.technical_notes({'video': 60.0})), ['NOT_CHECKED', 'NOT_CHECKED'])
        self.assertEqual(states(qa.technical_notes(GOOD)), ['PASS', 'NOT_CHECKED'])
        for lufs, peak, expected in ((None, None, ['NOT_CHECKED']),
                                     (-16.0, None, ['PASS','NOT_CHECKED']),
                                     (None, -2.0, ['NOT_CHECKED','PASS']),
                                     (-22.0, None, ['BROKEN','NOT_CHECKED']),
                                     (None, 0, ['NOT_CHECKED','BROKEN'])):
            with self.subTest(lufs=lufs, peak=peak):
                self.assertEqual(states(qa.technical_notes(GOOD, lufs, peak, 0)), ['PASS','PASS'] + expected)

    def test_decode_failure_stays_broken_with_unusable_values(self):
        self.assertEqual(states(qa.technical_notes(GOOD, NAN, NAN, 1)), ['PASS', 'BROKEN', 'NOT_CHECKED', 'NOT_CHECKED'])


class ReportCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def report(self, skip_decode=True):
        video = self.root / 'final.mp4'
        video.write_bytes(b'\0')
        report = qa.Report.__new__(qa.Report)
        report.notes = {n: [] for n in qa.RULES}
        report.broken, report.timed, report.runs, report.inputs = [], [], {}, {}
        report.duration, report.shots, report.evidence = 0, [], self.root
        report.a = SimpleNamespace(video=video, skip_decode=skip_decode, timeout=60)
        return report


class MediaTest(ReportCase):
    def media(self, audio='60.0', video='60.0', container='60.0', extra=(), log=None):
        report = self.report(skip_decode=log is None)
        probe = json.dumps({'streams': [{'codec_type': 'video', 'duration': video}, {'codec_type': 'audio', 'duration': audio}, *extra],
                            'format': {'duration': container}})

        def run(cmd, **kwargs):
            if cmd[0] == 'ffprobe': return subprocess.CompletedProcess(cmd, 0, probe, '')
            if cmd[0] == 'ffmpeg' and log is not None: return subprocess.CompletedProcess(cmd, 0, '', log)
            raise AssertionError(f'unexpected command: {cmd[0]}')

        with patch.object(qa.subprocess, 'run', side_effect=run): report.media()
        return report

    def test_unusable_stream_duration_is_not_checked_and_does_not_stop_the_report(self):
        for text in ('N/A', 'nan', 'inf', '-5.0'):
            with self.subTest(text=text):
                report = self.media(audio=text, video=text)
                self.assertEqual(set(states(report.notes[29])), {'NOT_CHECKED'})
                self.assertEqual(report.duration, 60.0)

    def test_unusable_container_duration_falls_back_to_the_streams(self):
        for text in ('N/A', 'nan', 'inf', None):
            with self.subTest(text=text):
                report = self.media(container=text)
                self.assertTrue(math.isfinite(report.duration))
                self.assertEqual(report.duration, 60.0)

    def test_stream_of_unknown_type_is_ignored(self):
        report = self.media(extra=[{'duration': '12.0'}])
        self.assertIn('PASS', states(report.notes[29]))
        self.assertNotIn('BROKEN', states(report.notes[29]))

    def test_file_name_is_not_a_decode_error(self):
        clean = LOG.format(name='trial and error.mp4', lufs='-16.3', peak='-1.4')
        self.assertEqual(set(states(self.media(log=clean).notes[29])), {'PASS'})
        report = self.media(log=clean + '[h264 @ 0000] error while decoding MB 1 2\n')
        self.assertEqual(states(report.notes[29]), ['PASS', 'BROKEN', 'PASS', 'PASS'])
        self.assertEqual(len(report.broken), 1)

    def test_peak_without_a_number_is_not_checked(self):
        report = self.media(log=LOG.format(name='final.mp4', lufs='-16.0', peak='-inf'))
        self.assertEqual(states(report.notes[29]), ['PASS', 'PASS', 'PASS', 'NOT_CHECKED'])

    def test_running_value_does_not_replace_an_invalid_final_reading(self):
        log = '[progress] I: -16.0 LUFS\n' + LOG.format(name='final.mp4', lufs='nan', peak='-0.1')
        self.assertEqual(states(self.media(log=log).notes[29]), ['PASS','PASS','NOT_CHECKED','BROKEN'])


class BedGapTest(ReportCase):
    def test_unusable_gap_is_not_checked(self):
        for text, expected in (('NaN', 'NOT_CHECKED'), ('Infinity', 'NOT_CHECKED'), ('null', 'NOT_CHECKED'), ('7.9', 'NOTE'), ('8', 'PASS')):
            with self.subTest(gap=text):
                report = self.report()
                done = subprocess.CompletedProcess([], 0, '{"bed_gap_db": %s}' % text, '')
                with patch.object(qa.subprocess, 'run', return_value=done): report.run('bed_gap', [26], [])
                self.assertEqual(report.runs['bed_gap']['state'], expected)
                self.assertEqual(report.state(26), expected)


if __name__ == '__main__': unittest.main()
