# -*- coding: utf-8 -*-
"""Run technical checks on synthesised Mandarin clips. This command never evaluates listening quality or release approval.

  python -X utf8 voice_gate.py <wav_dir> <lines.tsv> [--json out.json] [--no-asr]
  python -X utf8 voice_gate.py --one <clip.wav> "<the sentence>"
  python -X utf8 voice_gate.py --help

lines.tsv: one line per clip, "<id><TAB><text to be spoken>"; the clip is <wav_dir>/<id>.wav (any format ffmpeg reads).
<wav_dir>/gate_accept.tsv (optional): "<id><TAB><check><TAB><reason>" for findings checked by ear on this version
(check is one of burst, digital, offpunct, nopause, misread, listen). Rows need a reason. Accepted findings remain in the technical report.

Checks (rules and reasons: references/narration-and-pronunciation.md):
  burst     a sliver of sound (0.02-0.16 s) with silence on both sides, i.e. a puff of breath inside a pause
  digital   a pause holding >= 0.12 s of pure digital silence while the speech around it carries breath and room tone
  offpunct  a pause away from punctuation: >= 0.15 s inside a word, or >= 0.30 s between words
            (0.15-0.30 s between words is how people pause after 据说 / 1947年; printed as a note, not counted)
  nopause   a comma, colon or semicolon with no audible pause (< 0.06 s)
  misread   the recogniser heard different syllables from the script (pinyin compared, tones ignored; numbers are
            compared by value; words in Latin letters cannot be compared and are printed as notes)
  listen    one syllable differs and shares its initial or its final with the script (团/环, 长 zhang/chang):
            review the audio, then record the reason for accepting it or re-record
Exit code 0 = the technical checks ran on a nonempty list with no outstanding counts or missing clips.
1 = unresolved findings, missing clips, empty list or skipped ASR. 2 = could not run.
Thresholds were set on the clips of a narrated film of ten-odd minutes whose narration the creator approved by ear,
and on its raw (unshaped) takes. Clips are read at 24 kHz mono.
JSON verdict covers technical checks only. listening_review is always "not_assessed".
A human or an independent Astra reviewer scores the current audio using the weighted rubric in SKILL.md.
Needs ffmpeg on PATH and the Python packages numpy, faster_whisper, pypinyin, jieba. Speech recognition uses
Whisper large-v3 on a CUDA GPU when available, else Whisper medium on the CPU (slow; models download on first use)."""
import os, re, sys, json, glob, site, subprocess, difflib

if __name__ == "__main__" and any(a in ("-h", "--help") for a in sys.argv[1:]):
    print(__doc__)
    sys.exit(0)

import numpy as np

SR = 24000
FR = SR // 200                                   # 5 ms frames
PUNCT = "，、：；。？！—…,.:;?!"
SPOKEN = re.compile(r"[一-鿿A-Za-z0-9]")
CN = "零一二三四五六七八九"
INITIALS = ("zh", "ch", "sh", "b", "p", "m", "f", "d", "t", "n", "l", "g", "k", "h", "j", "q", "x", "r", "z", "c", "s", "y", "w")
NAMES = dict(burst="停顿里夹着小段声音", digital="停顿是纯静音", offpunct="停顿不在标点上", nopause="标点处没有停顿",
             misread="念的和文案对不上", listen="单字读音可疑，待实听")
NEED_ASR = ("offpunct", "nopause", "misread", "listen")


def pcm(path, sr=SR):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True)
    if r.returncode or not r.stdout:
        raise RuntimeError("cannot read " + path)
    return np.frombuffer(r.stdout, np.int16).astype(np.float32)


def db(x):
    return 20 * np.log10(max(float(np.sqrt((x ** 2).mean())), 1e-3) / 32768)


def frames(x):
    return np.array([db(x[i:i + FR]) for i in range(0, len(x) - FR, FR)])


def runs(q):
    out, i = [], 0
    while i < len(q):
        j = i
        while j < len(q) and q[j] == q[i]:
            j += 1
        out.append((bool(q[i]), i, j))
        i = j
    return out


def longest(q):
    best = cur = 0
    for v in q:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best


def bursts(e, thr=-50.0, min_sil=0.05, max_isl=0.16, min_isl=0.02):
    rs, out = runs(e < thr), []
    for k in range(1, len(rs) - 1):
        s, a, b = rs[k]
        (_, pa, pb), (_, na, nb) = rs[k - 1], rs[k + 1]
        if not s and min_isl <= (b - a) * 0.005 <= max_isl and (pb - pa) * 0.005 >= min_sil and (nb - na) * 0.005 >= min_sil \
                and pa > 4 and nb < len(e) - 4:
            out.append(dict(t=round(a * 0.005, 2), dur=round((b - a) * 0.005, 3), peak=round(float(e[a:b].max()), 1)))
    return out


def pauses(e, min_len=0.15):
    """Silences inside the clip, 30 dB under its own loud level: (start s, length s)."""
    out = []
    for s, a, b in runs(e < np.percentile(e, 95) - 30):
        if s and (b - a) * 0.005 >= min_len and a > 20 and b < len(e) - 20:
            out.append((a * 0.005, (b - a) * 0.005))
    return out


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


def hear(a16, words=False, beam=3):
    segs, _ = model().transcribe(a16, language="zh", beam_size=beam, word_timestamps=words, condition_on_previous_text=False,
                                 initial_prompt="以下是普通话的句子，使用简体中文。")
    segs = list(segs)
    if not words:
        return "".join(c for s in segs for c in s.text if SPOKEN.match(c))
    out = []
    for s in segs:
        for w in (s.words or []):
            cs = [c for c in w.word if SPOKEN.match(c)]
            d = (w.end - w.start) / max(1, len(cs))
            out += [(c, w.start + k * d, w.start + (k + 1) * d) for k, c in enumerate(cs)]
    return out


def num_readings(d):
    """Ways a run of digits may be said: digit by digit, and as a number."""
    out = ["".join(CN[int(c)] for c in d)]
    n = int(d)
    if n < 100000000 and not (len(d) > 1 and d[0] == "0"):
        def below(n):
            r, z = "", False
            for k in range(3, -1, -1):
                q = n // 10 ** k % 10
                if q:
                    r += ("零" if z and r else "") + CN[q] + ("", "十", "百", "千")[k]
                    z = False
                elif r:
                    z = True
            return r
        lo = n % 10000
        r = (below(n // 10000) + "万" if n >= 10000 else "") + ("零" if n >= 10000 and 0 < lo < 1000 else "") + below(lo)
        r = r or "零"
        out.append(r)
        if r.startswith("一十"):
            out.append(r[1:])
        out.append(r.replace("二百", "两百").replace("二千", "两千").replace("二万", "两万"))
    return list(dict.fromkeys(out))


def spell_numbers(s, like=""):
    """Digit runs -> a Chinese reading: the one that occurs in `like` if any, else year-style before 年, else the number."""
    def f(m):
        c = num_readings(m.group())
        for r in sorted(c, key=len, reverse=True):
            if r in like:
                return r
        if len(c) == 1 or (s[m.end():m.end() + 1] == "年" and len(m.group()) == 4):
            return c[0]
        return c[2] if len(c) > 2 and c[1].startswith("一十") else c[1]
    return re.sub(r"\d+", f, s)


def syl(s):
    """Toneless pinyin per character, read in context (地 after a verb phrase is de); Latin letters stand for themselves."""
    from pypinyin import lazy_pinyin
    py = lazy_pinyin(s, errors=lambda x: list(x))
    return [p.lower() for p in py] if len(py) == len(s) else [lazy_pinyin(c)[0].lower() for c in s]


def split_syl(p):
    for i in INITIALS:
        if p.startswith(i):
            return i, p[len(i):]
    return "", p


_jieba = None


def inside_word(spoken, idx):
    """Does a break after spoken[idx] fall inside a word?"""
    global _jieba
    if _jieba is None:
        import jieba, logging
        jieba.setLogLevel(logging.WARNING)
        _jieba = jieba
    n = 0
    for w in _jieba.cut("".join(spoken)):
        if n <= idx < n + len(w) - 1:
            return len(w) <= 4 and not re.fullmatch(r"[A-Za-z0-9]+", w)
        n += len(w)
    return False


def near_punct(text, idx_spoken, tol=1):
    """Is there punctuation right after the idx_spoken-th spoken character of text, give or take tol characters?"""
    pos = [i for i, c in enumerate(text) if SPOKEN.match(c)]
    for k in range(max(0, idx_spoken - tol), min(len(pos) - 1, idx_spoken + tol) + 1):
        seg = text[pos[k] + 1: pos[k + 1]] if k + 1 < len(pos) else text[pos[k] + 1:]
        if any(c in PUNCT or c.isspace() for c in seg):
            return True
    return False


def check(wav, text, asr=True):
    x = pcm(wav)
    e = frames(x)
    res = dict(burst=[], digital=[], offpunct=[], nopause=[], misread=[], listen=[], notes=[], dur=round(len(x) / SR, 2))
    res["n"] = len([c for c in text if SPOKEN.match(c)])
    res["burst"] = [f"{b['t']}s 处 {int(b['dur'] * 1000)}ms 的小段声音（{b['peak']} dB）" for b in bursts(e)]
    for t, d in pauses(e, 0.07):
        z = longest(e[int(t * 200):int((t + d) * 200)] <= -85.0) * 0.005          # frames with nothing at all in them
        if z >= 0.12:
            res["digital"].append(f"{t:.2f}s 处的停顿里有 {z:.2f}s 纯静音")
    if not asr:
        return res
    text = spell_numbers(text)                                   # numbers as they are said, punctuation kept
    spoken = [c for c in text if SPOKEN.match(c)]
    a16 = np.interp(np.arange(0, len(x), SR / 16000), np.arange(len(x)), x / 32768).astype(np.float32)
    ct = hear(a16, words=True)
    if len(ct) > 2 * len(spoken) + 8:                            # the recogniser fell into a loop: once more, greedy
        ct = hear(a16, words=True, beam=1)
    raw = "".join(c for c, _, _ in ct)
    ct2 = []                                                     # digits heard -> the reading the script has
    for m in re.finditer(r"\d+|.", raw):
        if m.group().isdigit():
            r = spell_numbers(m.group(), like="".join(spoken))
            t0, t1 = ct[m.start()][1], ct[m.end() - 1][2]
            ct2 += [(c, t0 + (t1 - t0) * k / len(r), t0 + (t1 - t0) * (k + 1) / len(r)) for k, c in enumerate(r)]
        else:
            ct2.append(ct[m.start()])
    ct = ct2
    heard = "".join(c for c, _, _ in ct)
    res["heard"] = heard
    rs, hs = syl("".join(spoken)), syl(heard)
    sm = difflib.SequenceMatcher(None, rs, hs, autojunk=False)
    t_of = {}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                t_of[i1 + k] = (ct[j1 + k][1], ct[j1 + k][2])
            continue
        ref_part, hyp_part = "".join(spoken[i1:i2]), heard[j1:j2]
        msg = f"文案「{''.join(spoken[max(0, i1 - 3):i1])}[{ref_part}]{''.join(spoken[i2:i2 + 3])}」 转写「{hyp_part[:24]}」"
        if re.search(r"[A-Za-z]", ref_part + hyp_part):
            res["notes"].append("外文，机器比不了，待实听：" + msg)
        elif len(hyp_part) > 3 * len(ref_part) + 6:
            res["notes"].append("识别程序在这里乱了，这一处没查到：" + msg)
        elif i2 - i1 == 1 and j2 - j1 == 1 and (split_syl(rs[i1])[0] == split_syl(hs[j1])[0] or split_syl(rs[i1])[1] == split_syl(hs[j1])[1]):
            res["listen"].append(msg)
        elif i2 == i1 and hyp_part in ("儿", "啊", "呢", "的", "了"):
            res["listen"].append(msg)
        else:
            res["misread"].append(msg)
    res["sim"] = round(sm.ratio(), 3)
    # pauses away from punctuation: place them by word times, confirm the doubtful ones by recognising the audio before the pause
    ps = pauses(e)

    def by_word_times(t, d):
        before = [i for i, (a, b) in t_of.items() if (a + b) / 2 < t + d / 2]
        return max(before) if before else None

    # Word times drift by a character or two, and a recogniser fed the whole clip completes a word that was cut in two.
    # So when any pause is not exactly at punctuation by word times, cut the clip at its pauses and recognise each
    # piece alone: a clean break shows as pieces that join into the script; a word cut in two shows as syllables said twice
    # or garbled at the joint (「…灯塔」+「他塔」+「塔顶上…」 for a pause put between 灯 and 塔).
    if any((lambda i: i is not None and i < len(spoken) - 1 and not near_punct(text, i, 0))(by_word_times(t, d)) for t, d in ps):
        like = "".join(spoken)
        cuts = [0.0] + [v for t, d in ps for v in (t + 0.04, t + d - 0.04)] + [len(x) / SR]
        pieces = [syl(spell_numbers(hear(a16[int(cuts[k] * 16000):int(cuts[k + 1] * 16000)]), like=like)) for k in range(0, len(cuts), 2)]
        cat = [p for piece in pieces for p in piece]
        ops = difflib.SequenceMatcher(None, rs, cat, autojunk=False).get_opcodes()
        ref_of = [None] * len(cat)                               # piece syllable -> script character
        extra = [False] * (len(cat) + 1)                         # syllables the script does not have (2 or more in a row)
        for tag, i1, i2, j1, j2 in ops:
            if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
                for k in range(j2 - j1):
                    ref_of[j1 + k] = i1 + k
            elif (j2 - j1) - (i2 - i1) >= 2 and sum(1 for c in cat[j1:j2] if re.fullmatch(r"[a-z]", c)) < 2 \
                    and not re.search(r"[A-Za-z]", "".join(spoken[i1:i2])):      # foreign words come back letter by letter: not comparable
                for k in range(j1, j2):
                    extra[k] = True
        joint = 0
        for (t, d), piece in zip(ps, pieces):
            joint += len(piece)                                  # the pause sits before cat[joint]
            left = [ref_of[k] for k in range(max(0, joint - 3), joint) if ref_of[k] is not None]
            right = [ref_of[k] for k in range(joint, min(len(cat), joint + 3)) if ref_of[k] is not None]
            twice = any(extra[max(0, joint - 2):joint + 2])
            if not left:
                continue
            idx2 = left[-1] + (joint - 1 - max(k for k in range(max(0, joint - 3), joint) if ref_of[k] is not None))
            idx2 = min(idx2, len(spoken) - 1)
            nxt = right[0] if right else idx2 + 1
            if idx2 >= len(spoken) - 1 and not twice:
                continue
            if not twice and any(near_punct(text, k, 0) for k in range(min(idx2, nxt - 1), max(idx2, nxt - 1) + 1)):
                continue
            where = f"{t:.2f}s 停了 {d:.2f}s：「{''.join(spoken[max(0, idx2 - 4):idx2 + 1])}｜{''.join(spoken[idx2 + 1:idx2 + 5])}」"
            if twice:
                res["offpunct"].append("断在词中间（断口两边的音节对不上文案），" + where)
            elif inside_word(spoken, idx2):
                res["offpunct"].append("断在词中间，" + where)
            elif d >= 0.30:
                res["offpunct"].append(where)
            else:
                res["notes"].append("没有标点的短停顿（词与词之间，不算错）：" + where)
    # commas, colons, semicolons that got no pause at all
    pos = [i for i, c in enumerate(text) if SPOKEN.match(c)]
    quiet = e < np.percentile(e, 95) - 30
    for i, c in enumerate(text):
        if c in "，：；,:;":
            p = max([k for k, q in enumerate(pos) if q < i], default=None)
            n = min([k for k, q in enumerate(pos) if q > i], default=None)
            if p is None or n is None or p not in t_of or n not in t_of:
                continue
            best = longest(quiet[max(0, int(t_of[p][0] * 200)):min(len(quiet), int(t_of[n][1] * 200))])
            if best * 0.005 < 0.06:
                res["nopause"].append(f"「{text[max(0, i - 4):i]}{c}{text[i + 1:i + 5]}」标点处只停了 {best * 5}ms")
    return res


def main():
    argv = list(sys.argv[1:])
    jpath = None
    if "--json" in argv:
        k = argv.index("--json")
        jpath = argv[k + 1]
        del argv[k:k + 2]
    asr = "--no-asr" not in argv
    one = "--one" in argv
    args = [a for a in argv if not a.startswith("--")]
    if len(args) < 2:
        print(__doc__)
        return 2
    if one:
        items, wdir = [("clip", args[1], args[0])], os.path.dirname(os.path.abspath(args[0]))
    else:
        wdir, items = args[0], []
        with open(args[1], encoding="utf-8-sig") as source:
            lines = source.read().splitlines()
        for ln in lines:
            if "\t" in ln and ln.strip():
                i, t = ln.split("\t", 1)
                items.append((i.strip(), t.strip(), None))
    accept = {}
    ap = os.path.join(wdir, "gate_accept.tsv")
    if os.path.exists(ap):
        with open(ap, encoding="utf-8-sig") as source:
            rows = source.read().splitlines()
        for ln in rows:
            f = ln.split("\t")
            if len(f) >= 3 and f[2].strip():
                accept[(f[0].strip(), f[1].strip())] = f[2].strip()
    tot = {k: 0 for k in NAMES}
    acc = {k: 0 for k in NAMES}
    report, missing, notes, chars, secs = [], [], [], 0, 0.0
    for n, (i, text, path) in enumerate(items):
        if path is None:
            c = [p for p in glob.glob(os.path.join(glob.escape(wdir), glob.escape(i) + ".*"))
                 if p.lower().rsplit(".", 1)[-1] in ("wav", "mp3", "flac", "m4a", "ogg")]
            path = c[0] if c else None
        if not path or not os.path.exists(path):
            missing.append(i)
            continue
        r = check(path, text, asr)
        chars += r["n"]
        secs += r["dur"]
        notes += [(i, s) for s in r["notes"]]
        for k in NAMES:
            if r[k]:
                why = accept.get((i, k))
                (acc if why is not None else tot)[k] += len(r[k])
                report.append((i, k, r[k], why))
        if (n + 1) % 25 == 0:
            print(f"  … {n + 1}/{len(items)}", flush=True)
    for i, k, lst, why in report:
        for s in lst:
            print(f"{'ok  (已接受：' + why + ')' if why else 'FAIL'}  {i}  {NAMES[k]}  {s}")
    for i, s in notes:
        print(f"note  {i}  {s}")
    print()
    print(f"句数 {len(items) - len(missing)}，共 {secs:.0f} 秒，{chars} 字，含停顿每分钟约 {chars / max(1, secs) * 60:.0f} 字")
    for k, nm in NAMES.items():
        print(f"{nm}：{tot[k]} 处" + (f"，另有 {acc[k]} 处已接受" if acc[k] else "") + (" （没跑识别，没查）" if not asr and k in NEED_ASR else ""))
    print(f"提示 {len(notes)} 条（外文词、词间短停顿，不计入）")
    if missing:
        print("找不到录音的句子：", " ".join(missing))
    bad = sum(tot.values()) + len(missing)
    if not items:
        verdict = "技术检查未完成，句子清单为空或没有有效行"
    elif not asr:
        verdict = "技术检查未完成，没跑识别，后四项没查"
    elif not bad:
        verdict = "技术检查通过"
    elif bad == tot["listen"]:
        verdict = f"技术检查有 {bad} 处疑音待实听。确认无误的写明理由记入 gate_accept.tsv，有问题的重录"
    else:
        verdict = "技术检查未通过"
    print(verdict)
    print("本脚本不评定听审。人工实听或 Astra 独立实听本版音频，依 SKILL.md 按六项加权，"
          "未取整总分达到 80 且无明确硬伤可通过。实听确认的错读或影响理解的断词截字须局部修复复听。")
    if jpath:
        with open(jpath, "w", encoding="utf-8") as output:
            json.dump(dict(totals=tot, accepted=acc, missing=missing, verdict=verdict, notes=notes,
                           listening_review="not_assessed",
                           findings=[dict(id=i, check=k, items=l, accepted=w) for i, k, l, w in report]),
                      output, ensure_ascii=False, indent=1)
    return 0 if items and asr and not bad else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as ex:
        print("没跑成：", repr(ex)[:300])
        sys.exit(2)
