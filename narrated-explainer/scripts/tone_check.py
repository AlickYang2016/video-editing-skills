# -*- coding: utf-8 -*-
"""Pitch per character for a stretch of a Mandarin take: is 数 said low (shǔ, 3rd tone) or high-falling (shù, 4th)?
A recogniser writes both readings as the same character, so a polyphone's tone can only be checked by pitch.

  python -X utf8 tone_check.py <clip.wav> "<sentence text>" "<phrase>"
  python -X utf8 tone_check.py --help

Prints for each character of the phrase: time span, median f0, start -> end f0 and minimum (Hz), plus the speaker's median
over the whole take. Read it as: 3rd tone sits low (well under the speaker's median), 4th starts high and falls.
Needs pause_map.py in the same folder, ffmpeg on PATH, numpy, faster_whisper."""
import sys

if __name__ == "__main__" and (len(sys.argv) < 4 or any(a in ("-h", "--help") for a in sys.argv[1:])):
    print(__doc__)
    sys.exit(0 if any(a in ("-h", "--help") for a in sys.argv[1:]) else 2)

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pause_map as P


def f0_track(a, sr=16000, hop=0.01, win=0.04, lo=75, hi=320):
    """Autocorrelation pitch track: one value per hop, 0 where unvoiced."""
    n = int(win * sr)
    h = int(hop * sr)
    out = []
    for i in range(0, len(a) - n, h):
        x = a[i:i + n] * np.hanning(n)
        e = float(np.sqrt(np.mean(x ** 2)))
        if e < 0.01:
            out.append(0.0)
            continue
        ac = np.correlate(x, x, "full")[n - 1:]
        ac /= ac[0] + 1e-9
        l0, l1 = int(sr / hi), int(sr / lo)
        k = l0 + int(np.argmax(ac[l0:l1]))
        out.append(sr / k if ac[k] > 0.45 else 0.0)
    return np.array(out), hop


def report(wav, text, phrase):
    ct, heard = P.char_times(wav, text)
    sc = [c for c in text if c.isalnum()]
    ph = [c for c in phrase if c.isalnum()]
    j = "".join(sc).find("".join(ph))
    if j < 0:
        raise SystemExit(f"phrase {phrase!r} is not in the sentence")
    a = P._pcm(wav)
    f0, hop = f0_track(a)
    print(os.path.basename(wav), "| heard:", heard)
    rows = []
    for k in range(len(ph)):
        x = ct[j + k]
        if not x:
            print("  ", ph[k], "(not aligned)")
            rows.append(None)
            continue
        seg = f0[int(x[1] / hop):int(x[2] / hop) + 1]
        v = seg[seg > 0]
        if len(v) < 2:
            print(f"   {ph[k]} {x[1]:.2f}-{x[2]:.2f}s  unvoiced")
            rows.append(None)
            continue
        print(f"   {ph[k]} {x[1]:.2f}-{x[2]:.2f}s  median {np.median(v):5.0f} Hz   {v[0]:4.0f} -> {v[-1]:4.0f}   min {v.min():4.0f}")
        rows.append((np.median(v), v[0], v[-1]))
    allv = f0[f0 > 0]
    if len(allv):
        print(f"   speaker median over the take {np.median(allv):.0f} Hz")
    return rows


if __name__ == "__main__":
    report(sys.argv[1], sys.argv[2], sys.argv[3])
