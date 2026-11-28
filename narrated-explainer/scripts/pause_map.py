# -*- coding: utf-8 -*-
"""Where does a narration clip actually pause?  For Mandarin clips.

  python -X utf8 pause_map.py <clip.wav> "<the sentence>"      every silence >= 0.07 s with the characters on each side,
                                                              placed by Whisper word timestamps (can drift by 1-2 chars)
  python -X utf8 pause_map.py --prefix <clip.wav>             every silence >= 0.12 s with the last characters said
                                                              before it, found by recognising only the audio before
                                                              the silence (robust to timestamp drift; use this one to
                                                              decide whether a pause sits on punctuation)
  python -X utf8 pause_map.py --help

As a module:  pauses(wav, text), pauses_by_prefix(wav), char_times(wav, text), silences(wav)   (tone_check.py uses it)
Needs ffmpeg on PATH and numpy, faster_whisper. Recognition uses Whisper large-v3 on a CUDA GPU when available,
else Whisper medium on the CPU."""
import os, sys, glob, subprocess, difflib, site

if __name__ == "__main__" and (len(sys.argv) < 2 or any(a in ("-h", "--help") for a in sys.argv[1:])):
    print(__doc__)
    sys.exit(0 if len(sys.argv) >= 2 else 2)

import numpy as np

PROMPT = "以下是普通话的句子，使用简体中文。"


def _pcm(p, sr=16000):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True)
    if r.returncode or not r.stdout:
        raise RuntimeError("cannot read " + p)
    return np.frombuffer(r.stdout, np.float32)


_model = None


def model():
    global _model
    if _model is None:
        for sp in site.getsitepackages():                     # Windows: let CTranslate2 find pip-installed CUDA DLLs
            for b in glob.glob(os.path.join(sp, "nvidia", "*", "bin")):
                if hasattr(os, "add_dll_directory"):
                    os.add_dll_directory(b)
                os.environ["PATH"] = b + os.pathsep + os.environ["PATH"]
        from faster_whisper import WhisperModel
        try:
            _model = WhisperModel("large-v3", device="cuda", compute_type="float16")
        except Exception:
            _model = WhisperModel("medium", device="cpu", compute_type="int8")
    return _model


def char_times(wav, text):
    """(char, start, end) for each spoken character of text (None where it could not be aligned), and what was heard."""
    a = _pcm(wav)
    segs, _ = model().transcribe(a, language="zh", word_timestamps=True, initial_prompt=PROMPT, condition_on_previous_text=False)
    asr = []
    for s in segs:
        for w in (s.words or []):
            cs = [c for c in w.word if c.isalnum()]
            for k, c in enumerate(cs):
                asr.append((c, w.start + (w.end - w.start) * k / len(cs), w.start + (w.end - w.start) * (k + 1) / len(cs)))
    sc = [c for c in text if c.isalnum()]
    sm = difflib.SequenceMatcher(None, sc, [c for c, _, _ in asr], autojunk=False)
    out = [None] * len(sc)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            out[blk.a + k] = (sc[blk.a + k], asr[blk.b + k][1], asr[blk.b + k][2])
    return out, "".join(c for c, _, _ in asr)


def silences(wav, thr_db=-38, min_len=0.07):
    """Quiet runs (18 dB under the clip's loud level) of at least min_len seconds: [(start, end)], clip length."""
    a = _pcm(wav)
    win = 160
    e = np.array([20 * np.log10(np.sqrt(np.mean(a[i:i + win] ** 2)) + 1e-9) for i in range(0, len(a) - win, win)])
    ref = np.percentile(e, 95)
    quiet = e < ref + thr_db + 20
    runs, st = [], None
    for i, q in enumerate(quiet):
        if q and st is None:
            st = i
        if not q and st is not None:
            if (i - st) * 0.01 >= min_len:
                runs.append((st * 0.01, i * 0.01))
            st = None
    return runs, len(a) / 16000


def pauses(wav, text):
    """[(start s, length s, 4 chars before, 4 chars after)], heard text. Placed by word timestamps: a guide only."""
    ct, heard = char_times(wav, text)
    runs, dur = silences(wav)
    sc = [c for c in text if c.isalnum()]
    res = []
    for r0, r1 in runs:
        if r0 < 0.05 or r1 > dur - 0.05:
            continue
        mid = (r0 + r1) / 2
        prev = max([i for i, x in enumerate(ct) if x and x[1] < mid] or [-1])
        res.append((round(r0, 2), round(r1 - r0, 2), "".join(sc[max(0, prev - 3):prev + 1]), "".join(sc[prev + 1:prev + 5])))
    return res, heard


def pauses_by_prefix(wav, min_len=0.12):
    """For every silence >= min_len: what had been said when it began (recognition of the audio before it only)."""
    a = _pcm(wav)
    runs, dur = silences(wav, min_len=min_len)
    out = []
    for r0, r1 in runs:
        if r0 < 0.15 or r1 > dur - 0.05:
            continue
        segs, _ = model().transcribe(a[:int((r0 + 0.03) * 16000)], language="zh", initial_prompt=PROMPT, condition_on_previous_text=False)
        said = "".join(c for s in segs for c in s.text if c.isalnum())
        out.append((round(r0, 2), round(r1 - r0, 2), said[-6:]))
    return out


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--prefix" in sys.argv[1:]:
        for t, d, said in pauses_by_prefix(args[0]):
            print(f"{t:6.2f}s  {d:.2f}s  …{said} |")
    else:
        if len(args) < 2:
            print(__doc__)
            sys.exit(2)
        res, heard = pauses(args[0], args[1])
        print("heard:", heard)
        for t, d, a, b in res:
            print(f"{t:6.2f}s  {d:.2f}s  {a} | {b}")
