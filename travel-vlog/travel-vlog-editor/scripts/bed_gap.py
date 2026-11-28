"""AUD-02: how far the music/ambience-only passages sit below the speech passages (audio.md).

usage: bed_gap.py <video.mp4 | audio.wav> (--srt subs.srt | --ass subs.ass [--styles Talk,VO]) [--min-gap 8] [--json]

The audio is read as 16 kHz mono (FFmpeg decodes a video or a non-16k wav into a temporary file). One-second
windows are classed as speech (speech covers >= 80 % of the window) or non-speech (< 5 %) from the SRT cues or
the ASS events of the given styles; the rest are mixed and ignored. `bed_gap_db` = median RMS of the speech
windows minus median RMS of the non-speech windows. `pass` is false when the gap is under --min-gap (8 dB, a default
taken from the benchmarks, not the creator's number) or there are fewer than 10 windows of either kind (`insufficient`: not
checked). The result is a note for the editor (qa.md): listen to the quiet passages before changing the mix; what the creator
objects to is music or ambience that jumps up or covers the creator's voice. Loudness and true peak are measured by qa_report.py.
Exit code 0; --strict exits 1 when `pass` is false (the old gate). Standard library only; nothing is written except
the temporary wav, which is removed.
"""
import argparse, array, json, math, os, pathlib, re, subprocess, sys, tempfile, wave

RATE = 16000


def srt_speech(path):
    text = pathlib.Path(path).read_text(encoding='utf-8-sig', errors='replace')
    pat = re.compile(r'(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)')
    out = []
    for m in pat.finditer(text):
        h, mi, s, ms, h2, mi2, s2, ms2 = (int(x) for x in m.groups())
        out.append((h * 3600 + mi * 60 + s + ms / 1000, h2 * 3600 + mi2 * 60 + s2 + ms2 / 1000))
    return sorted(out)


def ass_speech(path, styles=('Talk', 'VO', 'Caption')):
    out = []
    for line in pathlib.Path(path).read_text(encoding='utf-8-sig', errors='replace').splitlines():
        if not line.startswith('Dialogue:'):
            continue
        parts = line.split(',', 9)
        if len(parts) < 10 or parts[3].strip() not in styles:
            continue
        try:
            t = []
            for field in parts[1:3]:
                h, m, s = field.strip().split(':')
                t.append(int(h) * 3600 + int(m) * 60 + float(s))
        except ValueError:
            continue
        if t[1] > t[0]:
            out.append((t[0], t[1]))
    return sorted(out)


def read_wav(path):
    with wave.open(str(path), 'rb') as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError('expected 16-bit mono wav')
        rate = w.getframerate()
        data = array.array('h')
        data.frombytes(w.readframes(w.getnframes()))
        if sys.byteorder != 'little':
            data.byteswap()
    return data, rate


def to_wav16k(src, ffmpeg='ffmpeg'):
    fd, tmp = tempfile.mkstemp(suffix='.wav')
    os.close(fd)
    r = subprocess.run([ffmpeg, '-v', 'error', '-y', '-i', str(src), '-vn', '-ac', '1', '-ar', str(RATE), '-c:a', 'pcm_s16le', tmp],
                       capture_output=True, text=True, encoding='utf8', errors='replace')
    if r.returncode != 0:
        os.unlink(tmp)
        raise RuntimeError(r.stderr.strip()[-400:])
    return tmp


def rms_windows(samples, rate, window_s=1.0):
    """RMS in dBFS per window of window_s seconds."""
    n = int(rate * window_s)
    out = []
    for i in range(0, len(samples) - n + 1, n):
        chunk = samples[i:i + n]
        acc = 0
        for x in chunk:
            acc += x * x
        rms = math.sqrt(acc / n) / 32768.0
        out.append(20 * math.log10(rms) if rms > 0 else -120.0)
    return out


def coverage(speech, n_windows, window_s=1.0):
    cov = [0.0] * n_windows
    for s, e in speech:
        a, b = max(0, int(s // window_s)), min(n_windows - 1, int(e // window_s))
        for i in range(a, b + 1):
            lo, hi = i * window_s, (i + 1) * window_s
            cov[i] += max(0.0, min(hi, e) - max(lo, s)) / window_s
    return [min(1.0, c) for c in cov]


def _median(v):
    v = sorted(v)
    return v[len(v) // 2] if v else None


def _pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))] if v else None


def bed_gap(levels, cov, speech_min=0.8, nonspeech_max=0.05):
    speech = [l for l, c in zip(levels, cov) if c >= speech_min]
    bed = [l for l, c in zip(levels, cov) if c <= nonspeech_max]
    rep = dict(windows=len(levels), speech_windows=len(speech), nonspeech_windows=len(bed),
               speech_median_dbfs=round(_median(speech), 1) if speech else None,
               nonspeech_median_dbfs=round(_median(bed), 1) if bed else None,
               nonspeech_p90_dbfs=round(_pct(bed, 0.9), 1) if bed else None,
               nonspeech_share=round(len(bed) / len(levels), 3) if levels else None)
    rep['bed_gap_db'] = round(rep['speech_median_dbfs'] - rep['nonspeech_median_dbfs'], 1) if speech and bed else None
    rep['insufficient'] = len(speech) < 10 or len(bed) < 10
    return rep


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass
    p = argparse.ArgumentParser()
    p.add_argument('media', type=pathlib.Path)
    p.add_argument('--srt', type=pathlib.Path)
    p.add_argument('--ass', type=pathlib.Path)
    p.add_argument('--styles', default='Talk,VO,Caption', help='ASS styles that are speech (default Talk,VO,Caption: the project renderer and vlog.py; landscape.py writes overlays as Base too, so name its caption style here only if it is distinct)')
    p.add_argument('--min-gap', type=float, default=8.0)
    p.add_argument('--ffmpeg', default='ffmpeg')
    p.add_argument('--json', action='store_true')
    p.add_argument('--strict', action='store_true', help='exit 1 when the gap is under --min-gap or insufficient (the old gate)')
    a = p.parse_args(argv)
    if not (a.srt or a.ass):
        p.error('--srt or --ass is required')
    for f in (a.media, a.srt, a.ass):
        if f is not None and not f.exists():
            p.error(f'{f} does not exist')
    speech = srt_speech(a.srt) if a.srt else ass_speech(a.ass, tuple(s.strip() for s in a.styles.split(',') if s.strip()))
    tmp = None
    try:
        if a.media.suffix.lower() == '.wav':
            try:
                samples, rate = read_wav(a.media)
                if rate != RATE:
                    raise ValueError('resample')
            except ValueError:
                tmp = to_wav16k(a.media, a.ffmpeg)
                samples, rate = read_wav(tmp)
        else:
            tmp = to_wav16k(a.media, a.ffmpeg)
            samples, rate = read_wav(tmp)
    finally:
        if tmp:
            os.unlink(tmp)
    levels = rms_windows(samples, rate)
    rep = dict(media=str(a.media), speech_source='srt' if a.srt else 'ass', min_gap_db=a.min_gap,
               **bed_gap(levels, coverage(speech, len(levels))))
    rep['pass'] = (not rep['insufficient']) and rep['bed_gap_db'] is not None and rep['bed_gap_db'] >= a.min_gap
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print(f"speech windows {rep['speech_windows']} median {rep['speech_median_dbfs']} dBFS | "
              f"non-speech windows {rep['nonspeech_windows']} median {rep['nonspeech_median_dbfs']} p90 {rep['nonspeech_p90_dbfs']} dBFS | "
              f"bed_gap_db {rep['bed_gap_db']} (default {a.min_gap}) | {'PASS' if rep['pass'] else ('NOT_CHECKED: insufficient windows' if rep['insufficient'] else 'NOTE: listen to the quiet passages')}")
    return 1 if (a.strict and not rep['pass']) else 0


if __name__ == '__main__':
    sys.exit(main())
