"""render_speed.py: process counts, load sampling, retries and the encoder cache at their limits.

Offline: system load, RAM, process pool, clock and encoders are all replaced; no process is started and nothing is encoded.
"""
import contextlib
import ctypes
import io
import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import render_speed as rs

NAN, INF = float('nan'), float('inf')
NOW = 1_700_000_000.0
DAY = 86400


def plan(busy=0.0, free=64.0, cores=16, **kwargs):
    """rs.workers() on a made-up PC. `busy` / `free` may be an exception to raise."""
    load = dict(side_effect=busy) if isinstance(busy, Exception) else dict(return_value=busy)
    ram = dict(side_effect=free) if isinstance(free, Exception) else dict(return_value=(64.0, free))
    with patch.object(rs, 'cpu_busy', **load), patch.object(rs, 'ram_gb', **ram), \
            patch.object(rs.os, 'cpu_count', return_value=cores):
        return rs.workers(**kwargs)


class WorkersTest(unittest.TestCase):
    def test_smaller_of_cores_and_ram(self):
        self.assertEqual(plan(busy=50), 6)
        self.assertEqual(plan(busy=3), 13)                       # 15.52 idle cores: rounded down, then two left free
        self.assertEqual(plan(free=7.0, per_worker_gb=2), 2)
        self.assertEqual(plan(free=7.0, per_worker_gb=2, explain=True)['limited_by'], 'ram')
        self.assertEqual(plan(busy=50, explain=True)['limited_by'], 'cores')

    def test_never_below_one(self):
        self.assertEqual(plan(busy=100), 1)
        self.assertEqual(plan(free=1.0), 1)
        self.assertEqual(plan(cores=None), 1)
        self.assertEqual(plan(jobs=0), 1)

    def test_unusable_ram_estimate_allows_one_process(self):
        for value in (NAN, INF, -INF, -1):
            with self.subTest(per_worker_gb=value):
                self.assertEqual(plan(per_worker_gb=value), 1)
        for kwargs in (dict(leave_gb=NAN), dict(leave_gb=INF), dict(free=NAN), dict(leave_cores=NAN)):
            with self.subTest(**kwargs):
                self.assertEqual(plan(**kwargs), 1)

    def test_tiny_ram_estimate_keeps_its_floor(self):
        for value in (0, 0.01, 0.05):
            with self.subTest(per_worker_gb=value):
                self.assertEqual(plan(free=3.5, per_worker_gb=value), 10)

    def test_unreadable_load_or_ram_allows_one_process(self):
        for busy in (OSError('no load average'), NAN):
            with self.subTest(busy=busy):
                got = plan(busy=busy, explain=True)
                self.assertEqual((got['workers'], got['by_cpu'], got['cpu_busy']), (1, 1, 100))
        got = plan(free=ValueError('unrecognized configuration name'), explain=True)
        self.assertEqual((got['workers'], got['by_ram'], got['ram_free_gb'], got['limited_by']), (1, 1, 0.0, 'ram'))

    def test_jobs_and_cap(self):
        self.assertEqual(plan(jobs=3), 3)
        self.assertEqual(plan(cap=4), 4)
        self.assertEqual(plan(cap=0), 14)                        # 0 / None: no cap
        self.assertEqual(plan(cap=-3), 1)


class CpuBusyTest(unittest.TestCase):
    def windows(self, first, second):
        readings, slept = iter([first, second]), []

        def get_system_times(*counters):
            for counter, value in zip(counters, next(readings)): counter.value = value

        fake = SimpleNamespace(c_ulonglong=ctypes.c_ulonglong, byref=lambda counter: counter,
                               windll=SimpleNamespace(kernel32=SimpleNamespace(GetSystemTimes=get_system_times)))
        with patch.object(rs, 'ctypes', fake), patch.object(rs, 'os', SimpleNamespace(name='nt')), \
                patch.object(rs, 'time', SimpleNamespace(sleep=slept.append)):
            busy = rs.cpu_busy(sample=0.25)
        self.assertEqual(slept, [0.25])
        return busy

    def test_windows_samples_the_difference(self):               # (idle, kernel including idle, user)
        self.assertAlmostEqual(self.windows((100, 300, 100), (150, 400, 200)), 75.0)
        self.assertEqual(self.windows((100, 300, 100), (200, 400, 100)), 0.0)

    def test_windows_result_stays_in_range(self):
        self.assertEqual(self.windows((100, 300, 100), (100, 300, 100)), 100.0)   # counters did not move: no room assumed
        self.assertEqual(self.windows((100, 300, 100), (300, 400, 100)), 0.0)

    def test_load_average_elsewhere(self):
        for load, cores, expected in ((4.0, 8, 50.0), (40.0, 8, 100.0), (0.0, 8, 0.0), (0.25, None, 25.0)):
            fake = SimpleNamespace(name='posix', getloadavg=lambda: (load, 0, 0), cpu_count=lambda: cores)
            with self.subTest(load=load, cores=cores), patch.object(rs, 'os', fake):
                self.assertAlmostEqual(rs.cpu_busy(), expected)


class FakePool:
    """Runs each job at once in this process and records the pool sizes asked for."""
    sizes = []

    def __init__(self, max_workers=None, initializer=None, initargs=()):
        FakePool.sizes.append(max_workers)

    def __enter__(self): return self

    def __exit__(self, *exc): return False

    def submit(self, func, job):
        future = Future()
        try: future.set_result(func(job))
        except Exception as e: future.set_exception(e)
        return future


class RunParallelTest(unittest.TestCase):
    def setUp(self):
        FakePool.sizes = []
        for p in (patch.object(rs, 'ProcessPoolExecutor', FakePool), contextlib.redirect_stdout(io.StringIO())):
            p.__enter__()
            self.addCleanup(p.__exit__, None, None, None)

    def test_windows_pool_limit(self):
        for name, expected in (('nt', 61), ('posix', 100)):
            FakePool.sizes = []
            with self.subTest(name=name), patch.object(rs, 'os', SimpleNamespace(name=name)):
                self.assertEqual(rs.run_parallel(abs, [-1, -2], workers_n=100), [1, 2])
                self.assertEqual(FakePool.sizes, [expected])

    def test_dead_process_halves_the_pool_and_keeps_the_order(self):
        died, reported = [], {}

        def draw(job):
            if job == 2 and not died:
                died.append(job)
                raise BrokenProcessPool('out of RAM')
            return job * 10

        self.assertEqual(rs.run_parallel(draw, range(5), workers_n=4, on_done=reported.__setitem__), [0, 10, 20, 30, 40])
        self.assertEqual(FakePool.sizes, [4, 2])
        self.assertEqual(reported, {0: 0, 1: 10, 2: 20, 3: 30, 4: 40})

    def test_gives_up_with_a_single_process(self):
        def draw(job): raise BrokenProcessPool('out of RAM')
        with self.assertRaises(RuntimeError): rs.run_parallel(draw, [1], workers_n=3)
        self.assertEqual(FakePool.sizes, [3, 1])

    def test_error_in_the_drawing_code_is_not_retried(self):
        def draw(job): raise ValueError('bug')
        with self.assertRaisesRegex(ValueError, 'bug'): rs.run_parallel(draw, [1], workers_n=4)
        self.assertEqual(FakePool.sizes, [4])


def tested(working=None, codec='h264'):
    return {n: dict(ok=n == working, seconds=0.5, error=[] if n == working else ['no device']) for n in rs.HARDWARE[codec]}


class EncoderCacheTest(unittest.TestCase):
    """The cache says nvenc, a new test says qsv: the answer shows which of the two was used."""
    KEY = 'test-pc|ffmpeg|h264|1920x1080'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / 'encoders.json'
        self.probe = self.start(patch.object(rs, 'test_encoders', return_value=tested('h264_qsv')))
        self.start(patch.object(rs, '_cache_file', return_value=str(self.file)))
        self.start(patch.object(rs.socket, 'gethostname', return_value='test-pc'))
        self.start(patch.object(rs, 'time', SimpleNamespace(time=lambda: NOW)))

    def start(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def entry(self, **changes):
        return dict(dict(at=NOW - 100, tested=tested('h264_nvenc'), use='h264_nvenc'), **changes)

    def store(self, hit, **others):
        self.file.write_text(json.dumps({self.KEY: hit, **others}), encoding='utf-8')

    def stored(self):
        return json.loads(self.file.read_text(encoding='utf-8'))

    def test_valid_entry_is_used_for_a_week(self):
        for age in (0, 100, rs.CACHE_DAYS * DAY):
            with self.subTest(age=age):
                self.store(self.entry(at=NOW - age))
                self.assertEqual(rs.encoder(), 'h264_nvenc')
        self.probe.assert_not_called()
        self.store(self.entry(at=NOW - rs.CACHE_DAYS * DAY - 1))
        self.assertEqual(rs.encoder(), 'h264_qsv')
        self.probe.assert_called_once_with('ffmpeg', 'h264', '1920x1080')

    def test_remembered_software_answer_is_used(self):
        self.store(self.entry(tested=tested(), use='libx264'))
        self.assertEqual(rs.encoder(), 'libx264')
        self.probe.assert_not_called()

    def test_refresh_tests_again(self):
        self.store(self.entry())
        self.assertEqual(rs.encoder(refresh=True), 'h264_qsv')
        self.assertEqual(self.stored()[self.KEY]['use'], 'h264_qsv')

    def test_damaged_file_is_replaced(self):
        for raw in (b'', b'{broken', b'\xff\xfe', b'[]', b'[1]', b'"text"', b'3', b'null'):
            with self.subTest(raw=raw):
                self.file.write_bytes(raw)
                self.assertEqual(rs.encoder(), 'h264_qsv')
                self.assertEqual(self.stored()[self.KEY], dict(at=NOW, tested=tested('h264_qsv'), use='h264_qsv'))

    def test_damaged_entry_is_tested_again(self):
        incomplete = tested('h264_nvenc'); del incomplete['h264_amf']
        text_flag = tested(); text_flag['h264_nvenc']['ok'] = 'no'
        no_time = tested('h264_nvenc'); del no_time['h264_amf']['seconds']
        no_answer, no_tests, no_date = self.entry(), self.entry(), self.entry()
        del no_answer['use'], no_tests['tested'], no_date['at']
        cases = dict(text='text', number=3, array=[1], no_answer=no_answer, no_tests=no_tests, no_date=no_date,
                     date_text=self.entry(at='yesterday'), date_nan=self.entry(at=NAN), date_future=self.entry(at=NOW + DAY),
                     date_huge=self.entry(at=10**400), unknown_encoder=self.entry(use='something_else'),
                     contradiction=self.entry(use='h264_amf'), tests_array=self.entry(tested=[1]),
                     incomplete=self.entry(tested=incomplete), text_flag=self.entry(tested=text_flag), no_time=self.entry(tested=no_time))
        for name, hit in cases.items():
            with self.subTest(case=name):
                self.probe.reset_mock()
                self.store(hit)
                got = rs.encoder(explain=True)
                self.assertEqual((got['use'], got['at'], got['tested']), ('h264_qsv', NOW, tested('h264_qsv')))
                self.probe.assert_called_once()

    def test_other_entries_are_kept(self):
        self.store(self.entry(at=0), other={'at': 1})
        rs.encoder()
        self.assertEqual(self.stored()['other'], {'at': 1})
        self.assertEqual(self.stored()[self.KEY]['use'], 'h264_qsv')

    def test_failed_write_keeps_the_old_file(self):
        def half(data, stream, **kwargs):
            stream.write('{"half')
            raise OSError('disk full')

        self.store(self.entry(at=0), other={'at': 1})
        before = self.file.read_bytes()
        for target, attribute, effect in ((rs.json, 'dump', half), (rs.os, 'replace', PermissionError('in use'))):
            with self.subTest(fails=attribute), patch.object(target, attribute, side_effect=effect):
                self.assertEqual(rs.encoder(), 'h264_qsv')       # the answer is still given
            self.assertEqual(self.file.read_bytes(), before)
            self.assertEqual([p.name for p in self.file.parent.iterdir()], [self.file.name])

    def test_software_when_no_hardware_encoder_works(self):
        for codec, expected in (('h264', 'libx264'), ('hevc', 'libx265')):
            self.probe.return_value = tested(codec=codec)
            with self.subTest(codec=codec):
                self.assertEqual(rs.encoder(codec=codec), expected)


class TestEncodersTest(unittest.TestCase):
    def test_success_failure_and_timeout(self):
        def run(cmd, **kwargs):
            name = cmd[cmd.index('-c:v') + 1]
            if name == 'h264_nvenc': return subprocess.CompletedProcess(cmd, 0, '', '')
            if name == 'h264_qsv': return subprocess.CompletedProcess(cmd, 1, '', 'first line\nno device\n')
            raise subprocess.TimeoutExpired(cmd, kwargs['timeout'])

        with patch.object(rs.subprocess, 'run', side_effect=run):
            got = rs.test_encoders(size='640x360')
        self.assertEqual({n: (r['ok'], r['error']) for n, r in got.items()},
                         {'h264_nvenc': (True, []), 'h264_qsv': (False, ['no device']), 'h264_amf': (False, ['TimeoutExpired'])})

    def test_missing_ffmpeg_is_a_result_not_a_crash(self):
        with patch.object(rs.subprocess, 'run', side_effect=FileNotFoundError('ffmpeg')):
            got = rs.test_encoders(codec='hevc')
        self.assertEqual({r['ok'] for r in got.values()}, {False})
        self.assertEqual({tuple(r['error']) for r in got.values()}, {('FileNotFoundError',)})


if __name__ == '__main__': unittest.main()
