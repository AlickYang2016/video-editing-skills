# True-peak guard for a finished cut: measures the encoded AAC (ebur128 true peak). If it is above the limit, re-encodes
# only the audio with a gain trim + limiter and copies the video untouched, then measures the new file again.
# usage: tp_fix.py <in.mp4> <out.mp4> [limit dBTP, default -1.0]   (out may equal in only through a temp file)
import sys, re, subprocess, os
def meas(f):
    e = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", f, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace").stderr
    return float(re.findall(r"I:\s*(-?[\d.]+) LUFS", e)[-1]), float(re.findall(r"Peak:\s*(-?[\d.]+) dBFS", e)[-1])
def fix(src, dst, limit=-1.0):
    I, tp = meas(src)
    if tp <= limit - 0.2:
        if os.path.abspath(dst).lower() != os.path.abspath(src).lower():   # render_p passes src == dst with mixed slashes; copying a file onto itself truncated an episode file
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-c", "copy", "-movflags", "+faststart", dst], check=True)
        return I, tp, False
    tmp = dst + ".tmp.mp4"
    for gain in (0.0, -0.5, -1.0):                  # limiter only first (keeps loudness), small trims if AAC still overshoots
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:v", "-map", "0:a", "-c:v", "copy",
                        "-af", f"volume={gain:.2f}dB,alimiter=limit={10 ** ((limit - 1.2) / 20):.4f}:attack=2:release=60:level=disabled",
                        "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", tmp], check=True)
        I2, tp2 = meas(tmp)
        if tp2 <= limit - 0.1: break
    os.replace(tmp, dst)
    return I2, tp2, True
if __name__ == "__main__":
    lim = float(sys.argv[3]) if len(sys.argv) > 3 else -1.0
    I, tp, changed = fix(sys.argv[1], sys.argv[2], lim)
    print(f"integrated {I} LUFS, true peak {tp} dBTP, {'audio re-encoded' if changed else 'unchanged'}")
