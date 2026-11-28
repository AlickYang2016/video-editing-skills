# Sudden-loudness guard (travel-vlog-editor skill: tame any spot >= 9 dB louder than the surrounding 3 s).
# Measures momentary loudness of the encoded file every 0.1 s, finds stretches that jump >= 9 dB above the median of
# the previous 3 s, and re-encodes only the audio with a gain dip over those stretches (video stream copied).
# fix(src, dst) -> list of (start, end, dB cut); dst may equal src.
import subprocess, re, os
import numpy as np

def momentary(path):
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-af", "ebur128=metadata=1,ametadata=print:key=lavfi.r128.M",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    t, m, cur = [], [], None
    for line in p.stderr.splitlines():
        x = re.search(r"pts_time:([\d.]+)", line)
        if x: cur = float(x.group(1)); continue
        y = re.search(r"lavfi\.r128\.M=(-?[\d.]+|-?inf)", line)
        if y and cur is not None:
            try: t.append(cur); m.append(max(-70.0, float(y.group(1))))
            except ValueError: pass
    return np.array(t), np.array(m)

def spikes(path, jump=9.0, floor=-28.0):
    t, m = momentary(path)
    if len(t) < 40: return []
    dt = float(np.median(np.diff(t)))
    w = max(1, int(round(3.0 / dt)))
    out = []
    h = w // 2
    for k in range(h, len(t) - h):   # "surrounding 3 s": 1.5 s on each side, so a voice starting after silence is not a spike
        base = float(np.median(np.r_[m[k - h:k - 2], m[k + 3:k + h]]))
        if m[k] > floor and m[k] - base >= jump:
            ex = m[k] - base - 6.0   # bring it back to ~6 dB above its surroundings
            if out and t[k] - out[-1][1] <= 0.3: out[-1][1] = t[k] + 0.2; out[-1][2] = max(out[-1][2], ex)
            else: out.append([t[k] - 0.3, t[k] + 0.2, ex])
    return [(round(float(max(0, a)), 2), round(float(b), 2), round(float(c), 1)) for a, b, c in out]

def fix(src, dst, jump=9.0):
    sp = spikes(src, jump)
    if not sp: return []
    expr = "*".join(f"if(between(t,{a},{b}),{10 ** (-c / 20):.3f},1)" for a, b, c in sp)
    if dst.lower().endswith(".wav"):   # the renderer's mix: audio only, stays PCM
        tmp = os.path.splitext(dst)[0] + ".spk.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af", f"volume='{expr}':eval=frame", "-c:a", "pcm_s16le", tmp], check=True)
    else:
        tmp = os.path.splitext(dst)[0] + ".spk.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:v", "-map", "0:a", "-c:v", "copy",
                        "-af", f"volume='{expr}':eval=frame", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", tmp], check=True)
    os.replace(tmp, dst)
    return sp

if __name__ == "__main__":
    import sys
    print(spikes(sys.argv[1]) if len(sys.argv) < 3 else fix(sys.argv[1], sys.argv[2]))
