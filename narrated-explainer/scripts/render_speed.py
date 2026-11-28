#!/usr/bin/env python3
"""What a render script needs to be fast on any PC, without worker counts written for one machine
(references/render-and-delivery.md, section 渲染脚本写得快). Standard library only; tested on Python 3.12 and 3.13.
ffmpeg on PATH is needed only for the encoder test.

    import sys; sys.path.insert(0, "<folder holding this file>"); import render_speed as rs

1. Where does the time go?  Time each stage, then change the slowest one first.
       T = rs.Stages()
       with T.stage("绘图"): ...
       with T.stage("合成"): ...
       with T.stage("编码"): ...
       print(T.report())            # one line per stage, the slowest marked; put it in the delivery note

2. How many drawing processes?  From the cores and the RAM that are free right now, not a fixed number.
       n = rs.workers(per_worker_gb=1.5)                 # 1.5 = what ONE drawing process of this film needs (measure it once)
       frames = rs.run_parallel(draw_shot, shots, per_worker_gb=1.5)
   run_parallel keeps the order of `shots`, and when a process dies (out of RAM) it runs what is left again with
   half the processes. `draw_shot` must be a top-level function of an importable module, and the script needs
   `if __name__ == "__main__":` (Windows starts each process by importing the script again). Load what never changes
   (base map, fonts, icons) once per process with `init=`; write each result to its own file, never two processes
   to one file.

3. Which encoder?  Try the hardware ones on this PC with a one-second clip at the film's size; use the first that works.
       enc = rs.encoder(size="1920x1080")                # "h264_nvenc" / "h264_qsv" / "h264_amf", else "libx264"
   The answer is remembered per PC for a week (drivers change). Quality settings stay the project's own.
   The number of hardware encodes running at once is limited by the graphics card, not by the cores: keep the
   project's own number for that.

Not covered here, because it depends on the film: draw what does not move once and reuse it, and put everything that
changes the picture into the cache name (data, settings, a version number of the drawing code). Example: a route-map
cache keyed on the route only would keep serving maps drawn by the old label code after that code changed.

Command line:  python -X utf8 render_speed.py [--size 1920x1080] [--refresh]     what this PC can do right now
               python -X utf8 render_speed.py --selftest                          a small parallel run and a stage report
               python -X utf8 render_speed.py --help
"""
import contextlib
import ctypes
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool

HARDWARE = {"h264": ["h264_nvenc", "h264_qsv", "h264_amf"], "hevc": ["hevc_nvenc", "hevc_qsv", "hevc_amf"]}
SOFTWARE = {"h264": "libx264", "hevc": "libx265"}
CACHE_DAYS = 7


# ---- this PC, right now ----
def ram_gb():
    """(total, free) physical RAM in GB."""
    if os.name == "nt":
        class MEM(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + \
                       [(n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                                                          "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]
        m = MEM(); m.dwLength = ctypes.sizeof(MEM)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullTotalPhys / 2**30, m.ullAvailPhys / 2**30
    page = os.sysconf("SC_PAGE_SIZE")
    return os.sysconf("SC_PHYS_PAGES") * page / 2**30, os.sysconf("SC_AVPHYS_PAGES") * page / 2**30


def cpu_busy(sample=0.5):
    """Share of all cores in use right now, 0-100, measured over `sample` seconds."""
    if os.name == "nt":
        def times():
            idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
            ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
            return idle.value, kernel.value + user.value          # kernel time includes idle time
        i0, t0 = times(); time.sleep(sample); i1, t1 = times()
        return max(0.0, min(100.0, 100.0 * (1 - (i1 - i0) / max(1, t1 - t0))))
    return max(0.0, min(100.0, 100.0 * os.getloadavg()[0] / (os.cpu_count() or 1)))


def workers(per_worker_gb=1.0, leave_cores=2, leave_gb=3.0, jobs=None, cap=None, explain=False):
    """How many drawing processes to start now: the smaller of what the idle cores and the free RAM allow.
    leave_cores / leave_gb stay free for the encoder, background programs and whatever the owner is doing on the PC."""
    cores = os.cpu_count() or 1
    busy = cpu_busy()
    total, free = ram_gb()
    by_cpu = max(1, int(cores * (100 - busy) / 100) - leave_cores)
    by_mem = max(1, int((free - leave_gb) / max(0.05, per_worker_gb)))
    n = min(by_cpu, by_mem)
    if jobs is not None: n = min(n, max(1, jobs))
    if cap: n = min(n, cap)
    if explain:
        return dict(workers=n, cores=cores, cpu_busy=round(busy), ram_total_gb=round(total, 1), ram_free_gb=round(free, 1),
                    by_cpu=by_cpu, by_ram=by_mem, limited_by="ram" if by_mem < by_cpu else "cores")
    return n


def run_parallel(func, jobs, workers_n=None, init=None, initargs=(), on_done=None, **workers_kw):
    """func(job) for every job in separate processes; results in the order of `jobs`.
    A process that dies (usually out of RAM) does not lose the run: the unfinished jobs run again with half the processes.
    An exception raised by func itself is a bug in the drawing code and is raised here, not retried."""
    jobs = list(jobs)
    n = workers_n or workers(jobs=len(jobs), **workers_kw)
    results, done, todo = [None] * len(jobs), set(), list(range(len(jobs)))
    while todo:
        try:
            with ProcessPoolExecutor(max_workers=n, initializer=init, initargs=initargs) as pool:
                futures = {pool.submit(func, jobs[i]): i for i in todo}
                for f in as_completed(futures):
                    i = futures[f]
                    results[i] = f.result(); done.add(i)
                    if on_done: on_done(i, results[i])
        except (BrokenProcessPool, MemoryError):
            pass
        todo = [i for i in todo if i not in done]
        if todo:
            if n == 1: raise RuntimeError(f"{len(todo)} job(s) keep failing with a single process (out of RAM?)")
            n = max(1, n // 2)
            print(f"render_speed: a drawing process died, {len(todo)} job(s) again with {n} process(es)", flush=True)
    return results


# ---- encoder ----
def _cache_file():
    return os.path.join(tempfile.gettempdir(), "render_speed_encoders.json")


def test_encoders(ffmpeg="ffmpeg", codec="h264", size="1920x1080"):
    """Encode one second at `size` with each hardware encoder; {name: {"ok": bool, "seconds": float, "error": str}}."""
    out = {}
    for name in HARDWARE[codec]:
        cmd = [ffmpeg, "-hide_banner", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30", "-t", "1", "-c:v", name, "-f", "null", "-"]
        t0 = time.time()
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40)
            out[name] = dict(ok=r.returncode == 0, seconds=round(time.time() - t0, 2), error=(r.stderr or "").strip().splitlines()[-1:] if r.returncode else [])
        except (OSError, subprocess.TimeoutExpired) as e:
            out[name] = dict(ok=False, seconds=round(time.time() - t0, 2), error=[type(e).__name__])
    return out


def encoder(ffmpeg="ffmpeg", codec="h264", size="1920x1080", refresh=False, explain=False):
    """The encoder to use on this PC for this frame size: the first hardware encoder that really encodes, else software."""
    key = f"{socket.gethostname()}|{ffmpeg}|{codec}|{size}"
    cache = {}
    with contextlib.suppress(OSError, ValueError):
        cache = json.load(open(_cache_file(), encoding="utf-8"))
    hit = cache.get(key)
    if refresh or not hit or time.time() - hit.get("at", 0) > CACHE_DAYS * 86400:
        tested = test_encoders(ffmpeg, codec, size)
        hit = dict(at=time.time(), tested=tested, use=next((n for n in HARDWARE[codec] if tested[n]["ok"]), SOFTWARE[codec]))
        cache[key] = hit
        with contextlib.suppress(OSError):
            json.dump(cache, open(_cache_file(), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return hit if explain else hit["use"]


# ---- timing ----
class Stages:
    """Wall-clock time per stage. The same name used twice adds up (a stage that runs once per shot)."""

    def __init__(self):
        self.seconds, self.t0 = {}, time.time()

    @contextlib.contextmanager
    def stage(self, name):
        t = time.time()
        try:
            yield
        finally:
            self.add(name, time.time() - t)

    def add(self, name, seconds):
        self.seconds[name] = self.seconds.get(name, 0.0) + seconds

    def slowest(self):
        return max(self.seconds, key=self.seconds.get) if self.seconds else None

    def report(self):
        total = sum(self.seconds.values()) or 1e-9
        slow = self.slowest()
        fmt = lambda s: f"{int(s // 60)} 分 {int(s % 60):02d} 秒" if s >= 60 else f"{s:.1f} 秒"
        rows = [f"{name}　{fmt(s)}　{100 * s / total:.0f}%" + ("　← 最慢" if name == slow and len(self.seconds) > 1 else "") for name, s in self.seconds.items()]
        return "\n".join(["各阶段用时（合计 " + fmt(total) + "）"] + rows)


# ---- command line ----
def _square(x):   # top-level so that a child process can import it
    return sum(i * i for i in range(200000 + x)) % 1000


def main(argv):
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    if "--selftest" in argv:
        T = Stages()
        with T.stage("并行"):
            got = run_parallel(_square, range(24), cap=6)
        with T.stage("单进程"):
            want = [_square(x) for x in range(24)]
        print("parallel == serial:", got == want)
        print(T.report())
        return 0 if got == want else 1
    size = argv[argv.index("--size") + 1] if "--size" in argv else "1920x1080"
    w = workers(explain=True)
    print(f"电脑：{socket.gethostname()}　逻辑核心 {w['cores']}，现在占用 {w['cpu_busy']}%　内存 {w['ram_total_gb']} GB，空闲 {w['ram_free_gb']} GB")
    for gb in (0.5, 1.0, 2.0, 4.0):
        x = workers(per_worker_gb=gb, explain=True)
        print(f"  每个绘图进程约 {gb} GB → 开 {x['workers']} 个（受{'内存' if x['limited_by'] == 'ram' else '核心'}限制）")
    e = encoder(size=size, refresh="--refresh" in argv, explain=True)
    for name, r in e["tested"].items():
        print(f"  {name}　{'能用' if r['ok'] else '不能用'}　{r['seconds']} 秒" + ("" if r["ok"] else f"　{' '.join(r['error'])[:90]}"))
    print(f"编码器（{size}）：{e['use']}" + ("" if e["use"] not in SOFTWARE.values() else "（硬件编码都没试通，用处理器编码）"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
